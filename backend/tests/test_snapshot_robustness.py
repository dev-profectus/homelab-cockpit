"""Hostile or corrupt snapshots never break the API, the metrics or the Markdown summary."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from homelab_cockpit.app import app
from homelab_cockpit.collectors import _safe_float, _safe_int


def _live(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, snapshot: str | bytes) -> TestClient:
    snap = tmp_path / "snapshot.json"
    if isinstance(snapshot, bytes):
        snap.write_bytes(snapshot)
    else:
        snap.write_text(snapshot, encoding="utf-8")
    monkeypatch.setenv("COCKPIT_MODE", "live")
    monkeypatch.setenv("SNAPSHOT_PATH", str(snap))
    monkeypatch.setenv("SOC_STATE_PATH", str(tmp_path / "soc-state.json"))
    for name in ("ADGUARD_URL", "SIEM_URL", "GPU_OLLAMA_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("homelab_cockpit.app._METRICS_CACHE", None)
    return TestClient(app)


@pytest.mark.parametrize(
    "value", [float("nan"), float("inf"), float("-inf"), "NaN", "Infinity", "1e400"]
)
def test_safe_number_helpers_reject_non_finite_values(value: object) -> None:
    assert _safe_float(value, 1.5) == 1.5
    assert _safe_float(value, 1.5, min_val=0.0, max_val=100.0) == 1.5
    assert _safe_int(value, 7) == 7


def test_non_finite_host_readings_fall_back_everywhere(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    host = (
        '{"cpu_percent": NaN, "ram_used_gb": Infinity, "ram_total_gb": -Infinity, '
        '"cpu_temp_c": NaN, "battery_percent": 1e400, "battery_limit_percent": -1e400}'
    )
    client = _live(monkeypatch, tmp_path, f'{{"host": {host}}}')

    response = client.get("/api/overview")
    assert response.status_code == 200
    data = response.json()["host"]
    assert data["cpu_percent"] == 0.0
    assert data["ram_used_gb"] == 0.0
    assert data["ram_total_gb"] == 1.0
    assert data["cpu_temp_c"] is None
    assert (data["battery_percent"], data["battery_limit_percent"]) == (0, 0)

    metrics = client.get("/api/metrics").text
    summary = client.get("/api/summary.md").text
    for text in (metrics, summary, json.dumps(response.json())):
        assert "nan" not in text.lower().replace("nanoseconds", "")
        assert "inf" not in text.lower().replace("info", "")


@pytest.mark.parametrize("raw", ['"hot"', "null", "[]", "true"])
def test_unreadable_cpu_temperature_is_unknown(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, raw: str
) -> None:
    client = _live(monkeypatch, tmp_path, f'{{"host": {{"cpu_temp_c": {raw}}}}}')
    assert client.get("/api/overview").json()["host"]["cpu_temp_c"] is None
