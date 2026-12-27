"""GET /api/alerts with snapshots that are damaged, extreme or built to stall it."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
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


def _alerts(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, **snapshot: Any) -> list[dict]:
    path = tmp_path / "snapshot.json"
    snapshot.setdefault("generated_at", datetime.now(UTC).isoformat())
    path.write_text(json.dumps(snapshot), encoding="utf-8")
    monkeypatch.setenv("SNAPSHOT_PATH", str(path))
    response = client.get("/api/alerts")
    assert response.status_code == 200
    return response.json()["alerts"]


def _stopped(name: str) -> dict[str, str]:
    return {"name": name, "image": "x", "state": "exited", "status": "exited"}


def test_a_huge_name_does_not_stall_the_endpoint(monkeypatch, tmp_path: Path) -> None:
    start = time.perf_counter()
    (alert,) = _alerts(monkeypatch, tmp_path, containers=[_stopped("a" * 60_000)])
    assert time.perf_counter() - start < 1.0
    assert len(alert["message"]) < 300


def test_thousands_of_stopped_containers_make_a_short_message(monkeypatch, tmp_path: Path) -> None:
    containers = [_stopped(f"c{i}") for i in range(5000)]
    (alert,) = _alerts(monkeypatch, tmp_path, containers=containers)
    assert alert["message"].startswith("Stopped containers: c0, c1, ")
    assert alert["message"].endswith(" and 4980 more")


def test_twenty_containers_are_all_named(monkeypatch, tmp_path: Path) -> None:
    (alert,) = _alerts(monkeypatch, tmp_path, containers=[_stopped(f"c{i}") for i in range(20)])
    assert alert["message"].endswith("c19")


@pytest.mark.parametrize(("used", "total"), [(1e308, 5e-324), (1e308, 1), (64, 8)])
def test_memory_in_use_never_passes_the_total(monkeypatch, tmp_path: Path, used, total) -> None:
    host = {"ram_used_gb": used, "ram_total_gb": total}
    (alert,) = _alerts(monkeypatch, tmp_path, host=host)
    assert alert["message"] == "Memory usage at 100%"


@pytest.mark.parametrize(("percent", "shown"), [(1e308, "100.0% full"), (-1e308, None)])
def test_disk_use_stays_between_0_and_100(monkeypatch, tmp_path: Path, percent, shown) -> None:
    disk = {"device": "d", "mount": "/data", "model": "m", "used_gb": 1, "total_gb": 100}
    alerts = _alerts(monkeypatch, tmp_path, storage=[{**disk, "used_percent": percent}])
    assert [a["message"] for a in alerts] == ([f"Disk /data is {shown}"] if shown else [])


@pytest.mark.parametrize("stamp", [float("inf"), float("nan"), 1e18, "later", None])
def test_an_impossible_cooldown_time_is_not_an_active_alert(
    monkeypatch, tmp_path: Path, stamp: object
) -> None:
    state = tmp_path / "soc.json"
    state.write_text(json.dumps({"cooldowns": {"bad": stamp, "good": time.time() - 5}}))
    monkeypatch.setenv("SOC_STATE_PATH", str(state))
    (alert,) = _alerts(monkeypatch, tmp_path)
    assert alert["message"] == "Mini-SOC has 1 active HIGH/CRITICAL alert(s)"
