"""Automated test suite for Homelab Cockpit FastAPI backend."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from homelab_cockpit import collectors
from homelab_cockpit.app import app
from homelab_cockpit.demo_data import DEMO_STORE

client = TestClient(app)


def test_health_demo_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("COCKPIT_MODE", raising=False)
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["mode"] == "demo"


def test_health_version_matches_backend_and_frontend_packages() -> None:
    repo = Path(__file__).resolve().parents[2]
    backend = tomllib.loads((repo / "backend" / "pyproject.toml").read_text(encoding="utf-8"))
    frontend = json.loads((repo / "frontend" / "package.json").read_text(encoding="utf-8"))

    assert client.get("/api/health").json()["version"] == "1.5.0"
    assert backend["project"]["version"] == frontend["version"] == "1.5.0"


def test_overview_demo_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COCKPIT_MODE", "demo")
    res = client.get("/api/overview")
    assert res.status_code == 200
    body = res.json()
    assert body["mode"] == "demo"
    assert len(body["containers"]) >= 10
    assert body["adguard"]["reachable"] is True
    assert body["soc"]["reachable"] is True


def test_wake_gpu_demo_toggles_state(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COCKPIT_MODE", "demo")
    monkeypatch.delenv("COCKPIT_ACTION_TOKEN", raising=False)
    DEMO_STORE.gpu_online = False
    DEMO_STORE.gpu_models = []

    res = client.post("/api/gpu/wake")
    assert res.status_code == 200
    body = res.json()
    assert body["accepted"] is True
    assert body["gpu"]["state"] == "online"


def test_live_mode_reads_snapshot_file(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    snap = tmp_path / "snapshot.json"
    snap.write_text(
        json.dumps(
            {
                "generated_at": "2026-11-30T17:00:00+00:00",
                "host": {
                    "hostname": "homeserver-test",
                    "os_name": "Ubuntu 26.04.1 LTS",
                    "uptime_human": "5d 02h",
                    "cpu_percent": 7.5,
                    "ram_used_gb": 4.8,
                    "ram_total_gb": 15.4,
                    "cpu_temp_c": 46.0,
                    "battery_percent": 59,
                    "battery_limit_percent": 60,
                },
                "containers": [
                    {
                        "name": "caddy",
                        "image": "caddy:2",
                        "state": "running",
                        "status": "Up 5 days",
                        "health": "healthy",
                    }
                ],
                "storage": [
                    {
                        "device": "/dev/sdb",
                        "mount": "/",
                        "model": "SSD",
                        "used_gb": 33.0,
                        "total_gb": 98.0,
                        "used_percent": 33.7,
                        "temp_c": 25,
                        "smart_status": "PASSED",
                    }
                ],
                "backup": {
                    "last_snapshot_at": "2026-11-30T03:03:00+00:00",
                    "status": "healthy",
                },
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setenv("COCKPIT_MODE", "live")
    monkeypatch.setenv("SNAPSHOT_PATH", str(snap))
    monkeypatch.delenv("ADGUARD_URL", raising=False)
    monkeypatch.delenv("SIEM_URL", raising=False)
    monkeypatch.delenv("GPU_OLLAMA_URL", raising=False)

    res = client.get("/api/overview")
    assert res.status_code == 200
    body = res.json()
    assert body["mode"] == "live"
    assert body["host"]["hostname"] == "homeserver-test"
    assert len(body["containers"]) == 1
    assert body["backup"]["status"] == "healthy"


def test_live_wake_fail_closed_without_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COCKPIT_MODE", "live")
    monkeypatch.delenv("COCKPIT_ACTION_TOKEN", raising=False)
    res = client.post("/api/gpu/wake")
    assert res.status_code == 503


def test_live_wake_rejects_wrong_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COCKPIT_MODE", "live")
    monkeypatch.setenv("COCKPIT_ACTION_TOKEN", "test-secret-token")
    res = client.post("/api/gpu/wake", headers={"X-Action-Token": "wrong"})
    assert res.status_code == 401


def test_live_wake_succeeds_with_valid_token(monkeypatch: pytest.MonkeyPatch) -> None:
    called: list[tuple[str, str]] = []

    def fake_wol(mac: str, bcast: str, port: int = 9) -> None:
        called.append((mac, bcast))

    monkeypatch.setattr("homelab_cockpit.app.send_wol_magic_packet", fake_wol)
    monkeypatch.setenv("COCKPIT_MODE", "live")
    monkeypatch.setenv("COCKPIT_ACTION_TOKEN", "test-secret-token")
    monkeypatch.setenv("GPU_WOL_MAC", "AA:BB:CC:DD:EE:FF")
    monkeypatch.setenv("GPU_WOL_BROADCAST", "192.0.2.255")
    monkeypatch.delenv("GPU_OLLAMA_URL", raising=False)

    res = client.post("/api/gpu/wake", headers={"X-Action-Token": "test-secret-token"})
    assert res.status_code == 200
    assert called == [("AA:BB:CC:DD:EE:FF", "192.0.2.255")]


def test_wol_rejects_invalid_mac() -> None:
    with pytest.raises(ValueError):
        collectors.send_wol_magic_packet("not-a-mac", "192.0.2.255")


def test_prometheus_metrics_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COCKPIT_MODE", "demo")
    res = client.get("/api/metrics")
    assert res.status_code == 200
    assert "homelab_cpu_percent" in res.text
    assert "homelab_containers_running" in res.text
    assert "homelab_gpu_online" in res.text


def test_live_mode_flags_stale_snapshot(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    snap = tmp_path / "snapshot.json"
    snap.write_text(
        json.dumps(
            {
                "generated_at": "2025-01-01T00:00:00+00:00",
                "host": {
                    "hostname": "homeserver-test",
                    "os_name": "Ubuntu 26.04.1 LTS",
                    "uptime_human": "1d",
                    "cpu_percent": 5.0,
                    "ram_used_gb": 4.0,
                    "ram_total_gb": 16.0,
                },
                "containers": [],
                "storage": [],
                "backup": {"status": "healthy"},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("COCKPIT_MODE", "live")
    monkeypatch.setenv("SNAPSHOT_PATH", str(snap))
    monkeypatch.delenv("ADGUARD_URL", raising=False)
    monkeypatch.delenv("SIEM_URL", raising=False)
    monkeypatch.delenv("GPU_OLLAMA_URL", raising=False)

    res = client.get("/api/overview")
    assert res.status_code == 200
    body = res.json()
    assert body["snapshot_stale"] is True
    assert body["snapshot_age_seconds"] > 120


def test_overview_includes_telemetry_history(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COCKPIT_MODE", "demo")
    res = client.get("/api/overview")
    assert res.status_code == 200
    body = res.json()
    assert len(body["history"]) >= 5
    assert "cpu_percent" in body["history"][0]

def test_storage_and_backup_endpoints(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COCKPIT_MODE", "demo")
    res_storage = client.get("/api/storage")
    assert res_storage.status_code == 200
    disks = res_storage.json()
    assert len(disks) >= 1
    assert "smart_status" in disks[0]

    res_backup = client.get("/api/backup")
    assert res_backup.status_code == 200
    assert res_backup.json()["status"] == "healthy"

def test_containers_and_prometheus_content_type(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COCKPIT_MODE", "demo")
    res_c = client.get("/api/containers")
    assert res_c.status_code == 200
    assert len(res_c.json()) >= 10

    res_m = client.get("/api/metrics")
    assert res_m.status_code == 200
    assert "version=0.0.4" in res_m.headers["content-type"]
    assert "homelab_snapshot_stale" in res_m.text


def test_malformed_snapshot_does_not_500(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    snap = tmp_path / "bad.json"
    snap.write_text(
        json.dumps(
            {
                "generated_at": "2026-12-04T12:00:00+00:00",
                "host": {"cpu_percent": 145.0, "ram_used_gb": "bad", "ram_total_gb": -5},
                "containers": [
                    {"broken": True},
                    {"name": "ok", "image": "x", "state": "running", "status": "Up"},
                ],
                "storage": [{"missing_fields": 1}],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("COCKPIT_MODE", "live")
    monkeypatch.setenv("SNAPSHOT_PATH", str(snap))
    monkeypatch.delenv("ADGUARD_URL", raising=False)
    monkeypatch.delenv("SIEM_URL", raising=False)
    monkeypatch.delenv("GPU_OLLAMA_URL", raising=False)

    res = client.get("/api/overview")
    assert res.status_code == 200
    body = res.json()
    assert body["host"]["cpu_percent"] == 100.0
    assert len(body["containers"]) == 1
    assert body["storage"] == []


def test_invalid_cockpit_mode_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    from homelab_cockpit.config import load_settings

    monkeypatch.setenv("COCKPIT_MODE", "production")
    with pytest.raises(ValueError, match="Invalid COCKPIT_MODE"):
        load_settings()


def test_live_wake_brute_force_returns_429(monkeypatch: pytest.MonkeyPatch) -> None:
    from homelab_cockpit import app as app_mod

    app_mod._AUTH_FAILURES.clear()
    monkeypatch.setenv("COCKPIT_MODE", "live")
    monkeypatch.setenv("COCKPIT_ACTION_TOKEN", "correct-token")

    for _ in range(5):
        assert client.post("/api/gpu/wake", headers={"X-Action-Token": "wrong"}).status_code == 401
    res = client.post("/api/gpu/wake", headers={"X-Action-Token": "correct-token"})
    assert res.status_code == 429
    app_mod._AUTH_FAILURES.clear()
