"""Live homelab telemetry readers and pure-Python Wake-on-LAN sender."""

from __future__ import annotations

import base64
import http.client
import json
import math
import re
import socket
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from pydantic import ValidationError

from homelab_cockpit import __version__
from homelab_cockpit.config import Settings
from homelab_cockpit.models import (
    AdGuardStats,
    BackupStatus,
    ContainerInfo,
    DiskHealth,
    GpuStatus,
    HostMetrics,
    OverviewResponse,
    SocAlert,
    SocStatus,
)
from homelab_cockpit.soc_rules import OTHER_RULE, SEVERITY_ORDER, SOC_RULES

MAC_RE = re.compile(r"^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$")
# A real snapshot or upstream reply is a few KiB; anything past this is not read whole.
MAX_JSON_BYTES = 4 * 1024 * 1024
STALE_AFTER_SECONDS = 120


def _loads_bounded(raw: bytes) -> Any:
    """Parse JSON bytes, or None when oversized, not UTF-8, invalid or nested too deeply."""
    if len(raw) > MAX_JSON_BYTES:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):  # ValueError covers UnicodeDecodeError and JSON errors
        return None


def _read_json_file(path: Path) -> Any:
    """Read at most MAX_JSON_BYTES + 1 bytes so a giant file is never loaded whole."""
    try:
        with path.open("rb") as fh:
            return _loads_bounded(fh.read(MAX_JSON_BYTES + 1))
    except OSError:
        return None


def _safe_float(
    value: Any,
    default: float = 0.0,
    *,
    min_val: float | None = None,
    max_val: float | None = None,
) -> float:
    if isinstance(value, bool):  # float(True) == 1.0 is not a reading
        return default
    try:
        num = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    # NaN/Infinity are valid JSON for Python and would reach the API, metrics and summary.
    if not math.isfinite(num):
        return default
    if min_val is not None:
        num = max(min_val, num)
    if max_val is not None:
        num = min(max_val, num)
    return num


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):  # OverflowError: int(1e400)
        return default


def _http_get_json(
    url: str,
    *,
    timeout: float = 2.5,
    headers: dict[str, str] | None = None,
) -> dict[str, Any] | None:
    """Perform a minimal JSON GET using stdlib http.client (avoids urllib B310)."""
    if not url:
        return None
    try:  # a mistyped bracket or port raises here: that service is unreachable, not the API
        parsed = urlparse(url)
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"

    conn_cls = (
        http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
    )
    conn = conn_cls(parsed.hostname, port, timeout=timeout)
    try:
        conn.request("GET", path, headers=headers or {})
        resp = conn.getresponse()
        if resp.status >= 300:
            return None
        parsed_body = _loads_bounded(resp.read(MAX_JSON_BYTES + 1))
        return parsed_body if isinstance(parsed_body, dict) else None
    except (OSError, http.client.HTTPException):
        return None
    finally:
        conn.close()


def read_live_snapshot(settings: Settings) -> dict[str, Any]:
    """Read host-generated read-only JSON snapshot (containers, host, SMART, backup)."""
    if not settings.snapshot_path.is_file():
        return {}
    data = _read_json_file(settings.snapshot_path)
    return data if isinstance(data, dict) else {}


def parse_containers(snap: dict[str, Any]) -> list[ContainerInfo]:
    """Safely validate container items, skipping malformed entries."""
    raw = snap.get("containers")
    if not isinstance(raw, list):
        return []
    out: list[ContainerInfo] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        try:
            out.append(ContainerInfo(**item))
        except (ValidationError, TypeError, ValueError):
            continue
    return out


def _finite_disk(item: dict[str, Any]) -> dict[str, Any]:
    """Replace NaN/Infinity, so a damaged number does not hide the disk or its SMART verdict."""
    clean = dict(item)
    for key, fallback in (
        ("used_gb", 0.0),
        ("total_gb", 0.0),
        ("used_percent", 0.0),
        ("temp_c", None),
    ):
        try:
            number = float(clean[key])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue  # absent or not a number: left for the model to judge
        if not math.isfinite(number):
            clean[key] = fallback
        elif key == "used_percent":
            clean[key] = min(100.0, max(0.0, number))
    return clean


def parse_storage(snap: dict[str, Any]) -> list[DiskHealth]:
    """Safely validate disk health items, skipping malformed entries."""
    raw = snap.get("storage")
    if not isinstance(raw, list):
        return []
    out: list[DiskHealth] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        try:
            out.append(DiskHealth(**_finite_disk(item)))
        except (ValidationError, TypeError, ValueError):
            continue
    return out


def parse_backup(snap: dict[str, Any]) -> BackupStatus:
    """Safely extract backup status from snapshot."""
    backup_raw = snap.get("backup") if isinstance(snap.get("backup"), dict) else {}
    last_snap = backup_raw.get("last_snapshot_at")
    return BackupStatus(
        last_snapshot_at=str(last_snap) if last_snap is not None else None,
        status=str(backup_raw.get("status", "unknown")),
    )


def read_adguard_stats(settings: Settings) -> AdGuardStats:
    """Query AdGuard Home /control/stats endpoint if configured."""
    if not settings.adguard_url:
        return AdGuardStats(reachable=False)

    headers: dict[str, str] = {}
    if settings.adguard_user and settings.adguard_password:
        raw = f"{settings.adguard_user}:{settings.adguard_password}".encode()
        headers["Authorization"] = f"Basic {base64.b64encode(raw).decode('ascii')}"

    data = _http_get_json(f"{settings.adguard_url}/control/stats", timeout=2.5, headers=headers)
    if not data:
        return AdGuardStats(reachable=False)

    # Through a float: an integer too large for one would raise in the division below.
    total = int(_safe_float(data.get("num_dns_queries"), 0.0, min_val=0.0))
    blocked = int(_safe_float(data.get("num_blocked_filtering"), 0.0, min_val=0.0))
    pct = round(min(1.0, blocked / total) * 100.0, 1) if total > 0 else 0.0
    avg_sec = _safe_float(data.get("avg_processing_time"), 0.0, min_val=0.0)
    return AdGuardStats(
        reachable=True,
        total_queries=total,
        blocked_queries=blocked,
        blocked_percent=pct,
        avg_processing_ms=round(avg_sec * 1000.0, 1),
    )


def _soc_breakdown(active: list[tuple[str, float]]) -> list[SocAlert]:
    """Group active cooldowns by rule, worst first. Unknown rules share one entry."""
    grouped: dict[str, tuple[int, float]] = {}
    for key, seen in active:
        rule_id = key.split("|", 1)[0]
        if rule_id not in SOC_RULES:
            rule_id = OTHER_RULE[0]
        count, latest = grouped.get(rule_id, (0, seen))
        grouped[rule_id] = (count + 1, max(latest, seen))

    alerts = []
    for rule_id, (count, latest) in grouped.items():
        severity, title = SOC_RULES.get(rule_id, OTHER_RULE[1:])
        alerts.append(
            SocAlert(
                rule_id=rule_id,
                severity=severity,
                title=title,
                count=count,
                notified_at=datetime.fromtimestamp(latest, UTC).isoformat(timespec="seconds"),
            )
        )
    return sorted(alerts, key=lambda a: (SEVERITY_ORDER[a.severity], a.rule_id))


def read_soc_status(settings: Settings) -> SocStatus:
    """Check local log-sentinel /health endpoint and read-only shipper cooldown state."""
    health = (
        _http_get_json(f"{settings.siem_url}/health", timeout=2.0) if settings.siem_url else None
    )
    active: list[tuple[str, float]] = []
    monitored = ["/var/log/auth.log", "/var/log/ufw.log"]

    if settings.soc_state_path.is_file():
        try:
            state = _read_json_file(settings.soc_state_path)
            if isinstance(state, dict):
                files_map = state.get("files")
                if isinstance(files_map, dict) and files_map:
                    monitored = sorted(str(k) for k in files_map)
                cooldowns = state.get("cooldowns")
                if isinstance(cooldowns, dict):
                    now = time.time()
                    for key, ts in cooldowns.items():
                        try:
                            # A time far ahead, or infinite, would stay active for ever.
                            seen = float(ts)
                            if -300.0 < now - seen < 3600.0:
                                active.append((str(key), seen))
                        except (TypeError, ValueError, OverflowError):
                            continue
        except (ValueError, TypeError):
            pass

    return SocStatus(
        reachable=bool(health and health.get("status") == "ok"),
        service_version=str(health.get("version")) if health and health.get("version") else None,
        active_cooldown_alerts=len(active),
        monitored_sources=monitored,
        alerts=_soc_breakdown(active),
    )


def read_gpu_status(settings: Settings) -> GpuStatus:
    """Probe remote GPU worker Ollama /api/ps endpoint with a short timeout."""
    wol_ready = bool(settings.gpu_wol_mac and MAC_RE.match(settings.gpu_wol_mac))
    if not settings.gpu_ollama_url:
        return GpuStatus(state="unconfigured", wol_configured=wol_ready)

    data = _http_get_json(f"{settings.gpu_ollama_url}/api/ps", timeout=1.5)
    if data is None:
        return GpuStatus(state="sleeping", loaded_models=[], wol_configured=wol_ready)

    models_raw = data.get("models", [])
    loaded: list[str] = []
    if isinstance(models_raw, list):
        for item in models_raw:
            if isinstance(item, dict) and item.get("name"):
                size_vram = _safe_float(item.get("size_vram"), 0.0)
                if size_vram > 0:
                    gb = size_vram / (1024**3)
                    loaded.append(f"{item['name']} ({gb:.1f} GB)")
                else:
                    loaded.append(str(item["name"]))

    return GpuStatus(
        state="online",
        loaded_models=loaded,
        wol_configured=wol_ready,
    )


def send_wol_magic_packet(mac_address: str, broadcast_ip: str, port: int = 9) -> None:
    """Broadcast a standard 102-byte Wake-on-LAN Magic Packet over UDP."""
    if not MAC_RE.match(mac_address):
        raise ValueError("Invalid MAC address format (expected AA:BB:CC:DD:EE:FF).")

    clean_mac = mac_address.replace(":", "").replace("-", "")
    packet = b"\xff" * 6 + bytes.fromhex(clean_mac) * 16

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.sendto(packet, (broadcast_ip, port))


def build_live_overview(settings: Settings) -> OverviewResponse:
    """Aggregate all live telemetry sources into one resilient response."""
    snap = read_live_snapshot(settings)
    host_raw = snap.get("host", {}) if isinstance(snap.get("host"), dict) else {}

    raw_temp = host_raw.get("cpu_temp_c")
    temp = _safe_float(raw_temp, math.nan) if raw_temp is not None else math.nan
    cpu_temp = temp if math.isfinite(temp) else None  # unreadable reads as unknown, not 0 °C
    raw_bat = host_raw.get("battery_percent")
    bat_pct = _safe_int(raw_bat, 0) if raw_bat is not None else None
    raw_lim = host_raw.get("battery_limit_percent")
    bat_lim = _safe_int(raw_lim, 0) if raw_lim is not None else None

    ram_total = _safe_float(host_raw.get("ram_total_gb"), 1.0, min_val=0.1)
    host = HostMetrics(
        hostname=str(host_raw.get("hostname", "homeserver")),
        os_name=str(host_raw.get("os_name", "Linux")),
        uptime_human=str(host_raw.get("uptime_human", "unknown")),
        cpu_percent=_safe_float(host_raw.get("cpu_percent"), 0.0, min_val=0.0, max_val=100.0),
        ram_used_gb=_safe_float(
            host_raw.get("ram_used_gb"), 0.0, min_val=0.0, max_val=ram_total
        ),
        ram_total_gb=ram_total,
        cpu_temp_c=cpu_temp,
        battery_percent=bat_pct,
        battery_limit_percent=bat_lim,
    )

    raw_generated = str(snap.get("generated_at") or "")
    age_seconds = 0
    is_stale = not bool(snap)
    if raw_generated:
        try:
            gen_dt = datetime.fromisoformat(raw_generated)
            if gen_dt.tzinfo is None:
                gen_dt = gen_dt.replace(tzinfo=UTC)
            delta = int((datetime.now(UTC) - gen_dt).total_seconds())
            age_seconds = max(0, delta)
            # More than the staleness window in the future is a broken clock or file, not a
            # fresh reading: without this it would never turn stale.
            is_stale = delta > STALE_AFTER_SECONDS or delta < -STALE_AFTER_SECONDS
        except (ValueError, OverflowError):
            is_stale = True

    return OverviewResponse(
        mode="live",
        version=__version__,
        generated_at=raw_generated or datetime.now(UTC).isoformat(),
        snapshot_age_seconds=age_seconds,
        snapshot_stale=is_stale,
        host=host,
        containers=parse_containers(snap),
        storage=parse_storage(snap),
        backup=parse_backup(snap),
        adguard=read_adguard_stats(settings),
        soc=read_soc_status(settings),
        gpu=read_gpu_status(settings),
    )
