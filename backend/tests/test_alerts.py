"""GET /api/alerts: the dashboard's alert rules as structured data."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from homelab_cockpit import app as app_module

client = TestClient(app_module.app)


@pytest.fixture(autouse=True)
def _live_without_probes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app_module, "_METRICS_CACHE", None)
    monkeypatch.setenv("COCKPIT_MODE", "live")
    for name in ("ADGUARD_URL", "SIEM_URL", "GPU_OLLAMA_URL", "SOC_STATE_PATH"):
        monkeypatch.delenv(name, raising=False)


def _alerts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, **snapshot: Any
) -> dict[str, Any]:
    path = tmp_path / "snapshot.json"
    snapshot.setdefault("generated_at", datetime.now(UTC).isoformat())
    path.write_text(json.dumps(snapshot), encoding="utf-8")
    monkeypatch.setenv("SNAPSHOT_PATH", str(path))
    response = client.get("/api/alerts")
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    return response.json()


def _disk(percent: float) -> dict[str, Any]:
    return {
        "device": "/dev/sda",
        "mount": "/data",
        "model": "HDD",
        "used_gb": percent,
        "total_gb": 100,
        "used_percent": percent,
    }


def _container(name: str, state: str, health: str = "none") -> dict[str, str]:
    return {"name": name, "image": "x", "state": state, "status": state, "health": health}


def test_a_quiet_snapshot_has_no_alerts(monkeypatch, tmp_path: Path) -> None:
    body = _alerts(monkeypatch, tmp_path, storage=[_disk(85.0)])
    assert (body["count"], body["critical"], body["alerts"]) == (0, 0, [])
    assert body["mode"] == "live" and body["snapshot_stale"] is False


@pytest.mark.parametrize(("percent", "severity"), [(85.1, "warning"), (95.1, "critical")])
def test_a_full_disk(monkeypatch, tmp_path: Path, percent: float, severity: str) -> None:
    (alert,) = _alerts(monkeypatch, tmp_path, storage=[_disk(percent)])["alerts"]
    assert (alert["id"], alert["severity"]) == ("disk-/data", severity)


def test_stale_snapshot_and_stopped_container_critical_first(monkeypatch, tmp_path: Path) -> None:
    old = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    body = _alerts(
        monkeypatch,
        tmp_path,
        generated_at=old,
        containers=[_container("web", "exited"), _container("db", "running", "unhealthy")],
    )
    assert body["snapshot_stale"] is True
    assert [a["id"] for a in body["alerts"]] == [
        "containers-unhealthy",
        "snapshot-stale",
        "containers-stopped",
    ]
    assert (body["count"], body["critical"]) == (3, 1)


def test_soc_alerts_are_critical(monkeypatch, tmp_path: Path) -> None:
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"cooldowns": {"LS001|192.0.2.1": datetime.now(UTC).timestamp()}}))
    monkeypatch.setenv("SOC_STATE_PATH", str(state))
    body = _alerts(monkeypatch, tmp_path)
    assert [(a["id"], a["severity"]) for a in body["alerts"]] == [("soc", "critical")]
    assert "192.0.2.1" not in json.dumps(body)


def test_messages_are_sanitized(monkeypatch, tmp_path: Path) -> None:
    hostile = "web\n10.0.0.7 http://evil.example/x"
    body = _alerts(monkeypatch, tmp_path, containers=[_container(hostile, "dead")])
    (alert,) = body["alerts"]
    assert "10.0.0.7" not in alert["message"] and "evil" not in alert["message"]
    assert "\n" not in alert["message"]
