"""FastAPI entrypoint for Homelab Cockpit API + optional SPA static hosting."""

from __future__ import annotations

import hmac
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from homelab_cockpit import __version__
from homelab_cockpit.collectors import (
    build_live_overview,
    read_gpu_status,
    send_wol_magic_packet,
)
from homelab_cockpit.config import Settings, load_settings
from homelab_cockpit.demo_data import DEMO_STORE
from homelab_cockpit.models import ContainerInfo, GpuStatus, OverviewResponse, WakeResponse

app = FastAPI(
    title="Homelab Cockpit API",
    version=__version__,
    description="Zero-docker-socket homelab observability dashboard & authenticated GPU WoL.",
)


def _verify_action_token(settings: Settings, provided: str | None) -> None:
    """Enforce X-Action-Token (fail-closed in live mode)."""
    if settings.mode == "live":
        if not settings.action_token:
            raise HTTPException(
                status_code=503,
                detail="COCKPIT_ACTION_TOKEN is not configured on the server.",
            )
        if not provided or not hmac.compare_digest(provided, settings.action_token):
            raise HTTPException(status_code=401, detail="Invalid or missing X-Action-Token.")
        return

    if settings.action_token and (
        not provided or not hmac.compare_digest(provided, settings.action_token)
    ):
        raise HTTPException(status_code=401, detail="Invalid or missing X-Action-Token.")


@app.get("/api/health")
def health() -> dict[str, str]:
    """Liveness endpoint for container healthchecks and Uptime Kuma."""
    settings = load_settings()
    return {"status": "ok", "version": __version__, "mode": settings.mode}


@app.get("/api/overview", response_model=OverviewResponse)
def get_overview() -> OverviewResponse:
    """Return full aggregated telemetry snapshot."""
    settings = load_settings()
    if settings.mode == "live":
        return build_live_overview(settings)
    return DEMO_STORE.get_overview()


@app.get("/api/containers", response_model=list[ContainerInfo])
def get_containers() -> list[ContainerInfo]:
    """Return container status list."""
    return get_overview().containers


@app.get("/api/gpu/status", response_model=GpuStatus)
def get_gpu_status() -> GpuStatus:
    """Return live or simulated RTX GPU worker status."""
    settings = load_settings()
    if settings.mode == "live":
        return read_gpu_status(settings)
    return DEMO_STORE.get_gpu_status()


@app.post("/api/gpu/wake", response_model=WakeResponse)
def wake_gpu(
    x_action_token: Annotated[str | None, Header()] = None,
) -> WakeResponse:
    """Trigger Wake-on-LAN Magic Packet to wake the GPU workstation."""
    settings = load_settings()
    _verify_action_token(settings, x_action_token)

    if settings.mode == "demo":
        gpu = DEMO_STORE.wake_gpu()
        return WakeResponse(
            accepted=True,
            mode="demo",
            message="Simulated Wake-on-LAN packet sent; RTX GPU worker is now online.",
            gpu=gpu,
        )

    if not settings.gpu_wol_mac:
        raise HTTPException(status_code=503, detail="GPU_WOL_MAC is not configured.")

    try:
        send_wol_magic_packet(settings.gpu_wol_mac, settings.gpu_wol_broadcast)
    except (ValueError, OSError) as exc:
        raise HTTPException(status_code=500, detail=f"Failed to send WoL packet: {exc}") from exc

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
