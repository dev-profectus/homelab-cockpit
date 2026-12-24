"""Damaged snapshots and settings must degrade the dashboard, not break it."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from homelab_cockpit import app as cockpit

client = TestClient(cockpit.app, raise_server_exceptions=False)


@pytest.fixture
def snapshot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "snapshot.json"
    monkeypatch.setenv("COCKPIT_MODE", "live")
    monkeypatch.setenv("SNAPSHOT_PATH", str(path))
    monkeypatch.setenv("SOC_STATE_PATH", str(tmp_path / "soc.json"))
    for name in ("ADGUARD_URL", "SIEM_URL", "GPU_OLLAMA_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(cockpit, "_METRICS_CACHE", None)
    cockpit._LIVE_HISTORY.clear()
    return path


@pytest.mark.parametrize("number", ["NaN", "Infinity", "1e400", '"nan"', '"-inf"'])
def test_a_disk_with_non_finite_numbers_stays_listed(snapshot: Path, number: str) -> None:
    disk = (
        '{"device": "/dev/sda", "mount": "/data", "model": "HDD", "smart_status": "FAILED", '
        f'"used_gb": {number}, "total_gb": {number}, "used_percent": {number}, "temp_c": {number}}}'
    )
    snapshot.write_text(f'{{"storage": [{disk}]}}', encoding="utf-8")

    [seen] = client.get("/api/overview").json()["storage"]
    summary = client.get("/api/summary.md").text

    assert (seen["used_gb"], seen["total_gb"], seen["used_percent"], seen["temp_c"]) == (
        0.0,
        0.0,
        0.0,
        None,
    )
    assert "SMART failure on /data" in summary
    assert "nan" not in summary and "inf" not in summary


def test_a_backup_date_out_of_range_reads_as_unreadable(snapshot: Path) -> None:
    snapshot.write_text(
        '{"backup": {"last_snapshot_at": "0001-01-01T00:00:00+14:00"}}', encoding="utf-8"
    )

    response = client.get("/api/summary.md")

    assert response.status_code == 200
    assert "Restic backup timestamp is unreadable" in response.text


@pytest.mark.parametrize("url", ["http://adguard:80a", "http://adguard:99999", "http://[adguard"])
@pytest.mark.parametrize("setting", ["ADGUARD_URL", "SIEM_URL", "GPU_OLLAMA_URL"])
def test_a_mistyped_service_url_reads_as_unreachable(
    snapshot: Path, monkeypatch: pytest.MonkeyPatch, setting: str, url: str
) -> None:
    monkeypatch.setenv(setting, url)

    assert client.get("/api/overview").status_code == 200
    assert client.get("/api/summary.md").status_code == 200


def test_a_missing_snapshot_adds_no_history_sample(snapshot: Path) -> None:
    for _ in range(3):
        assert client.get("/api/overview").json()["history"] == []

    snapshot.write_text('{"host": {"cpu_percent": 40}}', encoding="utf-8")
    assert [p["cpu_percent"] for p in client.get("/api/overview").json()["history"]] == [40.0]

    snapshot.unlink()
    assert [p["cpu_percent"] for p in client.get("/api/overview").json()["history"]] == [40.0]
