"""/api/history: the in-memory trend of CPU, RAM, disk and DNS blocking."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from homelab_cockpit import app as app_module
from homelab_cockpit.app import HISTORY_MAX_SAMPLES, app


@pytest.fixture
def live(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("COCKPIT_MODE", "live")
    monkeypatch.setenv("SNAPSHOT_PATH", str(tmp_path / "snapshot.json"))
    for name in ("ADGUARD_URL", "SIEM_URL", "GPU_OLLAMA_URL"):
        monkeypatch.delenv(name, raising=False)
    app_module._LIVE_HISTORY.clear()
    monkeypatch.setattr(app_module, "_METRICS_CACHE", None)
    yield tmp_path
    app_module._LIVE_HISTORY.clear()


def write_snapshot(folder: Path, generated_at: str, disks: list[float]) -> None:
    (folder / "snapshot.json").write_text(
        json.dumps(
            {
                "generated_at": generated_at,
                "host": {"cpu_percent": 25.0, "ram_used_gb": 4.0, "ram_total_gb": 16.0},
                "storage": [
                    {
                        "device": f"/dev/sd{i}",
                        "mount": f"/disk{i}",
                        "model": "disk",
                        "used_gb": 1.0,
                        "total_gb": 2.0,
                        "used_percent": used,
                    }
                    for i, used in enumerate(disks)
                ],
            }
        ),
        encoding="utf-8",
    )


def test_history_reports_cpu_ram_and_the_fullest_disk(live: Path) -> None:
    write_snapshot(live, "2026-12-28T08:00:00+00:00", [10.0, 71.5, 30.0])
    with TestClient(app) as client:
        response = client.get("/api/history")
    body = response.json()
    assert response.headers["cache-control"] == "no-store"
    assert body["mode"] == "live"
    assert body["max_samples"] == HISTORY_MAX_SAMPLES
    assert body["count"] == len(body["points"]) == 1
    point = body["points"][0]
    assert (point["cpu_percent"], point["ram_percent"], point["disk_percent"]) == (25.0, 25.0, 71.5)


def test_history_without_disks_has_no_disk_reading(live: Path) -> None:
    write_snapshot(live, "2026-12-28T08:00:00+00:00", [])
    with TestClient(app) as client:
        assert client.get("/api/history").json()["points"][0]["disk_percent"] is None


def test_history_is_capped_and_cuts_a_huge_timestamp(live: Path) -> None:
    with TestClient(app) as client:
        for minute in range(HISTORY_MAX_SAMPLES + 5):
            # A readable time with an absurd fraction: fromisoformat() accepts it.
            stamp = f"2026-01-01T{minute // 60:02d}:{minute % 60:02d}:00.{'1' * 10_000}+00:00"
            write_snapshot(live, stamp, [50.0])
            client.get("/api/overview")
        points = client.get("/api/history").json()["points"]
    assert len(points) == HISTORY_MAX_SAMPLES
    assert points[0]["timestamp"].startswith("2026-01-01T00:05:00")
    assert max(len(p["timestamp"]) for p in points) <= 40


def test_demo_history_includes_the_disk_trend(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COCKPIT_MODE", "demo")
    with TestClient(app) as client:
        body = client.get("/api/history").json()
    assert body["count"] >= 5
    assert all(p["disk_percent"] is not None for p in body["points"])
