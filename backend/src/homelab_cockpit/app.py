"""FastAPI entrypoint for Homelab Cockpit API + optional SPA static hosting."""

from __future__ import annotations

import asyncio
import hmac
import logging
import threading
import time
from collections import deque
from collections.abc import Awaitable, Callable
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from homelab_cockpit import __version__
from homelab_cockpit.collectors import (
    build_live_overview,
    parse_backup,
    parse_containers,
    parse_storage,
    read_gpu_status,
    read_live_snapshot,
    send_wol_magic_packet,
)
from homelab_cockpit.config import Settings, load_settings
from homelab_cockpit.demo_data import DEMO_STORE
from homelab_cockpit.models import (
    AlertsResponse,
    BackupStatus,
    ContainerInfo,
    DiskHealth,
    GpuStatus,
    HistoryPoint,
    HistoryResponse,
    OverviewResponse,
    WakeResponse,
)
from homelab_cockpit.summary import collect_alerts, format_summary_markdown

logger = logging.getLogger(__name__)

# Hard caps of the in-memory trend: nothing is written to disk and a restart clears it.
HISTORY_MAX_SAMPLES = 60
_MAX_TIMESTAMP_LEN = 40  # the timestamp is text from the snapshot file
_LIVE_HISTORY: deque[HistoryPoint] = deque(maxlen=HISTORY_MAX_SAMPLES)
_HISTORY_LOCK = threading.Lock()
_METRICS_CACHE_LOCK = threading.Lock()
_METRICS_CACHE: tuple[float, OverviewResponse] | None = None


class _SharedReading[T]:
    """One live reading at a time: whoever asks while it runs waits for that same one.

    A reading waits up to 6 s for services that do not answer. It runs in a thread of its own,
    so any number of readers neither repeats it nor takes the threads the other endpoints use.
    """

    def __init__(self) -> None:
        self._pool = ThreadPoolExecutor(max_workers=1)
        self._lock = threading.Lock()
        self._current: Future[T] | None = None

    async def get(self, read: Callable[[Settings], T], settings: Settings) -> T:
        with self._lock:
            if self._current is None or self._current.done():
                self._current = self._pool.submit(read, settings)
            current = self._current
        # Shielded: a client that disconnects must not cancel the reading for the others.
        return await asyncio.shield(asyncio.wrap_future(current))


_OVERVIEW_READING: _SharedReading[OverviewResponse] = _SharedReading()
_GPU_READING: _SharedReading[GpuStatus] = _SharedReading()

_WAKE_LOCK = threading.Lock()
_AUTH_FAILURES: deque[float] = deque()
_LAST_WOL_AT: float = 0.0
_MAX_AUTH_FAILURES_PER_MIN = 5
# The value in .env.example is public, so a file copied without changing it has no token.
_NO_TOKEN = ("", "change-me-to-a-long-random-token")
_WOL_COOLDOWN_SECONDS = 10.0

app = FastAPI(
    title="Homelab Cockpit API",
    version=__version__,
    description="Zero-docker-socket homelab observability dashboard & authenticated GPU WoL.",
)


# Every response: the dashboard must not be framed (the wake button) or MIME-sniffed.
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}
# API only: live telemetry and briefings must not sit in browser or proxy caches.
API_HEADERS = {"Cache-Control": "no-store"}


@app.middleware("http")
async def _security_headers(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    response = await call_next(request)
    extra = API_HEADERS if request.url.path.startswith("/api/") else {}
    for name, value in {**SECURITY_HEADERS, **extra}.items():
        response.headers.setdefault(name, value)
    return response


def _token_matches(provided: str | None, expected: str) -> bool:
    """Constant-time compare on bytes.

    compare_digest() raises TypeError (a 500) on str with non-ASCII characters; Starlette
    decodes header bytes as latin-1, so encoding back gives the bytes the client sent.
    """
    if not provided:
        return False
    return hmac.compare_digest(provided.encode("latin-1", "replace"), expected.encode("utf-8"))


def _verify_action_token(settings: Settings, provided: str | None) -> None:
    """Enforce X-Action-Token (fail-closed in live mode) with brute-force throttling."""
    # One lock from the check to the record: requests in parallel must not all be counted
    # against the same, still empty, list of failures.
    with _WAKE_LOCK:
        now = time.monotonic()
        while _AUTH_FAILURES and now - _AUTH_FAILURES[0] > 60.0:
            _AUTH_FAILURES.popleft()
        if len(_AUTH_FAILURES) >= _MAX_AUTH_FAILURES_PER_MIN:
            raise HTTPException(
                status_code=429,
                detail="Too many failed token attempts. Wait 60 seconds.",
            )
        if settings.mode == "live" and settings.action_token in _NO_TOKEN:
            raise HTTPException(
                status_code=503,
                detail="COCKPIT_ACTION_TOKEN is not configured on the server.",
            )
        if settings.action_token and not _token_matches(provided, settings.action_token):
            _AUTH_FAILURES.append(now)
            raise HTTPException(status_code=401, detail="Invalid or missing X-Action-Token.")


@app.get("/api/health")
async def health() -> dict[str, str]:
    """Liveness endpoint for container healthchecks and Uptime Kuma."""
    settings = load_settings()
    return {"status": "ok", "version": __version__, "mode": settings.mode}


async def _get_overview_for_metrics() -> OverviewResponse:
    """Cache live overview briefly (10s) so frequent Prometheus scrapes avoid extra probes."""
    global _METRICS_CACHE
    settings = load_settings()
    if settings.mode != "live":
        return await get_overview()
    now = time.monotonic()
    with _METRICS_CACHE_LOCK:
        if _METRICS_CACHE is not None and now - _METRICS_CACHE[0] < 10.0:
            return _METRICS_CACHE[1]
    ov = await get_overview()
    with _METRICS_CACHE_LOCK:
        _METRICS_CACHE = (time.monotonic(), ov)
    return ov


@app.get("/api/metrics", response_class=PlainTextResponse)
async def get_prometheus_metrics() -> PlainTextResponse:
    """Expose key homelab gauges in Prometheus plaintext exposition format."""
    ov = await _get_overview_for_metrics()
    running = sum(1 for c in ov.containers if c.state == "running")
    gpu_up = 1 if ov.gpu.state == "online" else 0
    lines = [
        "# HELP homelab_cpu_percent Current host CPU utilization percentage.",
        "# TYPE homelab_cpu_percent gauge",
        f"homelab_cpu_percent {ov.host.cpu_percent}",
        "# HELP homelab_ram_used_gb Host RAM used in GiB.",
        "# TYPE homelab_ram_used_gb gauge",
        f"homelab_ram_used_gb {ov.host.ram_used_gb}",
        "# HELP homelab_containers_running Running Docker containers.",
        "# TYPE homelab_containers_running gauge",
        f"homelab_containers_running {running}",
        "# HELP homelab_containers_total Total Docker containers.",
        "# TYPE homelab_containers_total gauge",
        f"homelab_containers_total {len(ov.containers)}",
        "# HELP homelab_adguard_blocked_percent Percentage of DNS queries blocked.",
        "# TYPE homelab_adguard_blocked_percent gauge",
        f"homelab_adguard_blocked_percent {ov.adguard.blocked_percent}",
        "# HELP homelab_soc_active_alerts Active HIGH/CRITICAL Mini-SOC alerts in cooldown.",
        "# TYPE homelab_soc_active_alerts gauge",
        f"homelab_soc_active_alerts {ov.soc.active_cooldown_alerts}",
        "# HELP homelab_gpu_online Whether the GPU worker is online (1) or asleep (0).",
        "# TYPE homelab_gpu_online gauge",
        f"homelab_gpu_online {gpu_up}",
        "# HELP homelab_snapshot_stale Host collector snapshot older than 120s (1=stale).",
        "# TYPE homelab_snapshot_stale gauge",
        f"homelab_snapshot_stale {1 if ov.snapshot_stale else 0}",
        "",
    ]
    return PlainTextResponse(
        "\n".join(lines),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )


@app.get("/api/alerts", response_model=AlertsResponse)
async def get_alerts() -> AlertsResponse:
    """Active alerts, critical first: the dashboard's rules for Uptime Kuma, cron or a bot.

    Messages carry no hostnames, device names, addresses or secrets.
    """
    ov = await _get_overview_for_metrics()
    alerts = sorted(collect_alerts(ov, datetime.now(UTC)), key=lambda a: a.severity != "critical")
    return AlertsResponse(
        mode=ov.mode,
        generated_at=ov.generated_at,
        snapshot_stale=ov.snapshot_stale,
        count=len(alerts),
        critical=sum(a.severity == "critical" for a in alerts),
        alerts=alerts,
    )


@app.get("/api/summary.md")
async def get_summary_markdown() -> Response:
    """Read-only operational briefing in Markdown, without hostnames, addresses or secrets."""
    return Response(
        content=format_summary_markdown(await _get_overview_for_metrics()),
        media_type="text/markdown; charset=utf-8",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


def _record_live_history(ov: OverviewResponse) -> list[HistoryPoint]:
    """Append a new sample to the in-memory ring buffer whenever generated_at advances."""
    ram_pct = round((ov.host.ram_used_gb / ov.host.ram_total_gb) * 100.0, 1)
    point = HistoryPoint(
        timestamp=ov.generated_at[:_MAX_TIMESTAMP_LEN],
        cpu_percent=ov.host.cpu_percent,
        ram_percent=ram_pct,
        adguard_blocked_percent=ov.adguard.blocked_percent,
        disk_percent=max((d.used_percent for d in ov.storage), default=None),
    )
    # A missing or unreadable snapshot (stale with no age) has only placeholder zeros.
    measured = not (ov.snapshot_stale and ov.snapshot_age_seconds == 0)
    with _HISTORY_LOCK:
        if not measured:
            return list(_LIVE_HISTORY)
        if not _LIVE_HISTORY or _LIVE_HISTORY[-1].timestamp != point.timestamp:
            _LIVE_HISTORY.append(point)
        return list(_LIVE_HISTORY)


def _read_overview(settings: Settings) -> OverviewResponse:
    ov = build_live_overview(settings)
    ov.history = _record_live_history(ov)
    return ov


@app.get("/api/overview", response_model=OverviewResponse)
async def get_overview() -> OverviewResponse:
    """Return full aggregated telemetry snapshot."""
    settings = load_settings()
    if settings.mode == "live":
        return await _OVERVIEW_READING.get(_read_overview, settings)
    return DEMO_STORE.get_overview()


@app.get("/api/history", response_model=HistoryResponse)
async def get_history() -> HistoryResponse:
    """Recent CPU, RAM, fullest-disk and DNS-block readings, oldest first.

    It shares the 10 s cache of /api/metrics, so polling it keeps the trend going without extra
    probes.
    """
    ov = await _get_overview_for_metrics()
    if ov.mode == "live":
        with _HISTORY_LOCK:
            points = list(_LIVE_HISTORY)
    else:
        points = ov.history
    return HistoryResponse(
        mode=ov.mode, max_samples=HISTORY_MAX_SAMPLES, count=len(points), points=points
    )


@app.get("/api/containers", response_model=list[ContainerInfo])
def get_containers() -> list[ContainerInfo]:
    """Return container status list without probing external HTTP dependencies."""
    settings = load_settings()
    if settings.mode == "live":
        return parse_containers(read_live_snapshot(settings))
    return DEMO_STORE.get_overview().containers


@app.get("/api/storage", response_model=list[DiskHealth])
def get_storage() -> list[DiskHealth]:
    """Return SMART disk health and filesystem usage list without external probes."""
    settings = load_settings()
    if settings.mode == "live":
        return parse_storage(read_live_snapshot(settings))
    return DEMO_STORE.get_overview().storage


@app.get("/api/backup", response_model=BackupStatus)
def get_backup_status() -> BackupStatus:
    """Return latest Restic encrypted offsite backup status without external probes."""
    settings = load_settings()
    if settings.mode == "live":
        return parse_backup(read_live_snapshot(settings))
    return DEMO_STORE.get_overview().backup


@app.get("/api/gpu/status", response_model=GpuStatus)
async def get_gpu_status() -> GpuStatus:
    """Return live or simulated GPU worker status."""
    settings = load_settings()
    if settings.mode == "live":
        return await _GPU_READING.get(read_gpu_status, settings)
    return DEMO_STORE.get_gpu_status()


@app.post("/api/gpu/wake", response_model=WakeResponse)
def wake_gpu(
    x_action_token: Annotated[str | None, Header()] = None,
) -> WakeResponse:
    """Trigger Wake-on-LAN Magic Packet to wake the GPU workstation."""
    global _LAST_WOL_AT
    settings = load_settings()
    _verify_action_token(settings, x_action_token)

    if settings.mode == "demo":
        gpu = DEMO_STORE.wake_gpu()
        return WakeResponse(
            accepted=True,
            mode="demo",
            message="Simulated Wake-on-LAN packet sent; GPU worker is now online.",
            gpu=gpu,
        )

    if not settings.gpu_wol_mac:
        raise HTTPException(status_code=503, detail="GPU_WOL_MAC is not configured.")

    now = time.monotonic()
    with _WAKE_LOCK:
        if _LAST_WOL_AT and (now - _LAST_WOL_AT) < _WOL_COOLDOWN_SECONDS:
            raise HTTPException(
                status_code=429,
                detail="Wake-on-LAN cooldown active. Wait a few seconds before retrying.",
            )
        _LAST_WOL_AT = now

    try:
        send_wol_magic_packet(settings.gpu_wol_mac, settings.gpu_wol_broadcast)
    except (ValueError, OSError):
        with _WAKE_LOCK:
            _LAST_WOL_AT = 0.0  # nothing went out: the next try is not a repeat
        logger.exception("Failed to send Wake-on-LAN magic packet")
        raise HTTPException(status_code=500, detail="Failed to send Wake-on-LAN packet.") from None

    return WakeResponse(
        accepted=True,
        mode="live",
        message="Wake-on-LAN Magic Packet broadcast to LAN. Workstation boots in ~15-25s.",
        gpu=read_gpu_status(settings),
    )


def _mount_frontend(dist_dir: Path) -> None:
    """Serve compiled React SPA if present (production container)."""
    if not (dist_dir / "index.html").is_file():
        return
    assets_dir = dist_dir / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str) -> FileResponse:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found")
        candidate = (dist_dir / full_path).resolve()
        if candidate.is_file() and candidate.is_relative_to(dist_dir.resolve()):
            return FileResponse(candidate)
        return FileResponse(dist_dir / "index.html")


_mount_frontend(load_settings().frontend_dist)
