"""Hostile or corrupt snapshots never break the API, the metrics or the Markdown summary."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from homelab_cockpit import collectors
from homelab_cockpit.app import app
from homelab_cockpit.collectors import MAX_JSON_BYTES, _safe_float, _safe_int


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


# Deep enough to exhaust the C recursion limit on every platform (Linux allows far more
# nesting than Windows), and still only ~200 KB.
DEPTH = 100_000
DEEP = '{"a": ' + "[" * DEPTH + "]" * DEPTH + "}"


@pytest.mark.parametrize(
    "snapshot",
    [
        DEEP,
        b'{"host": {"hostname": "\xff"}}',
        b"\x00\x01\x02",
        '{"host": {"hostname": "' + "x" * (5 * 1024 * 1024) + '"}}',
    ],
    ids=["deeply-nested", "not-utf8", "binary", "over-4-mib"],
)
def test_unusable_snapshots_read_as_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, snapshot: str | bytes
) -> None:
    client = _live(monkeypatch, tmp_path, snapshot)
    for url in ("/api/overview", "/api/containers", "/api/storage", "/api/backup"):
        assert client.get(url).status_code == 200, url
    overview = client.get("/api/overview").json()
    assert overview["snapshot_stale"] is True
    assert overview["host"]["hostname"] == "homeserver"
    assert client.get("/api/metrics").status_code == 200
    assert client.get("/api/summary.md").status_code == 200


def test_giant_snapshot_is_not_read_whole(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    client = _live(monkeypatch, tmp_path, "{}")
    giant = tmp_path / "snapshot.json"
    with giant.open("wb") as fh:
        fh.write(b'{"pad": "')
        fh.truncate(64 * 1024 * 1024)  # sparse 64 MiB file
    read_sizes: list[int] = []
    real_open = Path.open

    def spy_open(self: Path, *args, **kwargs):
        fh = real_open(self, *args, **kwargs)
        real_read = fh.read

        def read(size: int = -1) -> bytes:
            read_sizes.append(size)
            return real_read(size)

        fh.read = read
        return fh

    monkeypatch.setattr(Path, "open", spy_open)
    assert client.get("/api/overview").json()["snapshot_stale"] is True
    assert read_sizes and all(0 < size <= MAX_JSON_BYTES + 1 for size in read_sizes)


def test_deeply_nested_soc_state_is_ignored(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    client = _live(monkeypatch, tmp_path, "{}")
    (tmp_path / "soc-state.json").write_text(DEEP, encoding="utf-8")
    response = client.get("/api/overview")
    assert response.status_code == 200
    assert response.json()["soc"]["active_cooldown_alerts"] == 0


@pytest.mark.parametrize(
    "body",
    [DEEP.encode(), b"\xff\xfe", b"x" * (MAX_JSON_BYTES + 10), b"[1]"],
    ids=["deep", "not-utf8", "oversized", "list"],
)
def test_upstream_json_that_cannot_be_used_is_none(
    monkeypatch: pytest.MonkeyPatch, body: bytes
) -> None:
    class FakeResponse:
        status = 200

        def read(self, size: int = -1) -> bytes:
            return body if size < 0 else body[:size]

    class FakeConnection:
        def __init__(self, *_a: object, **_k: object) -> None: ...
        def request(self, *_a: object, **_k: object) -> None: ...
        def getresponse(self) -> FakeResponse:
            return FakeResponse()

        def close(self) -> None: ...

    monkeypatch.setattr(collectors.http.client, "HTTPConnection", FakeConnection)
    assert collectors._http_get_json("http://upstream.invalid/api") is None


def _at(seconds_from_now: float) -> str:
    return (datetime.now(UTC) + timedelta(seconds=seconds_from_now)).isoformat()


@pytest.mark.parametrize(
    ("generated_at", "stale"),
    [
        (lambda: _at(-30), False),
        (lambda: _at(60), False),  # small clock skew between collector and API
        (lambda: _at(3600), True),
        (lambda: "2999-01-01T00:00:00+00:00", True),
        (lambda: _at(-600), True),
        (lambda: "9999-12-31T23:59:59-23:59", True),
        (lambda: "not a date", True),
    ],
    ids=["fresh", "skew", "hour-ahead", "year-2999", "old", "max-date", "invalid"],
)
def test_future_snapshots_are_stale(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, generated_at, stale: bool
) -> None:
    client = _live(monkeypatch, tmp_path, json.dumps({"generated_at": generated_at()}))
    overview = client.get("/api/overview").json()
    assert overview["snapshot_stale"] is stale
    assert overview["snapshot_age_seconds"] >= 0
    assert f"homelab_snapshot_stale {int(stale)}" in client.get("/api/metrics").text
