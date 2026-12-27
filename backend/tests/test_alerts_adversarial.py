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
