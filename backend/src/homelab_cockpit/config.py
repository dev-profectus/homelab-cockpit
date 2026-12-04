"""Runtime configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    """Application settings with safe defaults (demo mode when unconfigured)."""

    mode: str
    snapshot_path: Path
    soc_state_path: Path
    adguard_url: str
    adguard_user: str
    adguard_password: str
    siem_url: str
    gpu_ollama_url: str
    gpu_wol_mac: str
    gpu_wol_broadcast: str
    action_token: str
    frontend_dist: Path


def load_settings() -> Settings:
    """Read current environment settings (fail-closed on invalid COCKPIT_MODE)."""
    mode = os.getenv("COCKPIT_MODE", "demo").strip().lower()
    if mode not in ("demo", "live"):
        raise ValueError(f"Invalid COCKPIT_MODE '{mode}': expected 'demo' or 'live'.")

    return Settings(
        mode=mode,
        snapshot_path=Path(os.getenv("SNAPSHOT_PATH", "/data/snapshot.json")),
        soc_state_path=Path(os.getenv("SOC_STATE_PATH", "/data/soc-state.json")),
        adguard_url=os.getenv("ADGUARD_URL", "").strip().rstrip("/"),
        adguard_user=os.getenv("ADGUARD_USER", "").strip(),
        adguard_password=os.getenv("ADGUARD_PASSWORD", "").strip(),
        siem_url=os.getenv("SIEM_URL", "").strip().rstrip("/"),
        gpu_ollama_url=os.getenv("GPU_OLLAMA_URL", "").strip().rstrip("/"),
        gpu_wol_mac=os.getenv("GPU_WOL_MAC", "").strip(),
        gpu_wol_broadcast=os.getenv("GPU_WOL_BROADCAST", "192.168.1.255").strip(),
        action_token=os.getenv("COCKPIT_ACTION_TOKEN", "").strip(),
        frontend_dist=Path(os.getenv("FRONTEND_DIST", "/app/static")),
    )
