"""Unit tests for the read-only host telemetry collector."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

COLLECTOR_PATH = Path(__file__).resolve().parents[2] / "collector" / "cockpit-collector.py"


def _load_collector():
    spec = importlib.util.spec_from_file_location("cockpit_collector", COLLECTOR_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_backup_status_after_reboot_is_unknown_not_degraded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mod = _load_collector()
    monkeypatch.setattr(mod.shutil, "which", lambda _name: "/usr/bin/systemctl")
    monkeypatch.setattr(
        mod.subprocess,
        "run",
        lambda *_a, **_kw: SimpleNamespace(
            returncode=0,
            stdout="Result=success\nExecMainExitTimestamp=\n",
        ),
    )
    res = mod._read_backup_status()
    assert res["status"] == "unknown"
    assert res["last_snapshot_at"] is None


def test_smart_rejects_invalid_device_path() -> None:
    mod = _load_collector()
    assert mod._read_smart("/etc/passwd") == ("UNKNOWN", None, None)
    assert mod._read_smart("/dev/sda; rm -rf /") == ("UNKNOWN", None, None)
