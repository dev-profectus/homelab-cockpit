"""Many readers at once cost one live reading and do not hold up the other endpoints."""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from homelab_cockpit import app as cockpit

READERS = 200


@pytest.fixture(autouse=True)
def live_box(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COCKPIT_MODE", "live")
    monkeypatch.setenv("SNAPSHOT_PATH", str(tmp_path / "snapshot.json"))
    for name in ("ADGUARD_URL", "SIEM_URL", "GPU_OLLAMA_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(cockpit, "_METRICS_CACHE", None)


def slowed(monkeypatch: pytest.MonkeyPatch, name: str, seconds: float) -> list[float]:
    """Make one reading of the app slow and return the list its start times go to."""
    original: Callable[..., Any] = getattr(cockpit, name)
    starts: list[float] = []
    lock = threading.Lock()

    def slow(settings: Any) -> Any:
        with lock:
            starts.append(time.perf_counter())
        time.sleep(seconds)
        return original(settings)

    monkeypatch.setattr(cockpit, name, slow)
    return starts


async def burst(paths: list[str]) -> tuple[list[httpx.Response], float]:
    """Ask for every path at once, then for health; returns the replies and health's delay."""
    transport = httpx.ASGITransport(app=cockpit.app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", timeout=60) as http:
        asked = [asyncio.create_task(http.get(path)) for path in paths]
        await asyncio.sleep(0.2)
        start = time.perf_counter()
        assert (await http.get("/api/health")).status_code == 200
        waited = time.perf_counter() - start
        return await asyncio.gather(*asked), waited


@pytest.mark.parametrize(
    ("path", "reading"),
    [("/api/overview", "build_live_overview"), ("/api/gpu/status", "read_gpu_status")],
)
def test_a_burst_shares_one_reading(
    path: str, reading: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    starts = slowed(monkeypatch, reading, 1.5)

    replies, health_delay = asyncio.run(burst([path] * READERS))

    assert {r.status_code for r in replies} == {200}
    assert len({r.text for r in replies}) == 1
    assert len(starts) == 1
    assert health_delay < 1.0


def test_metrics_and_summary_share_the_reading_of_the_dashboard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    starts = slowed(monkeypatch, "build_live_overview", 0.6)

    replies, _ = asyncio.run(burst(["/api/overview", "/api/metrics", "/api/summary.md"] * 10))

    assert {r.status_code for r in replies} == {200}
    assert len(starts) == 1


def test_a_request_after_the_reading_ended_gets_a_new_one(monkeypatch: pytest.MonkeyPatch) -> None:
    starts = slowed(monkeypatch, "build_live_overview", 0.0)

    for _ in range(3):
        replies, _ = asyncio.run(burst(["/api/overview"]))
        assert replies[0].status_code == 200

    assert len(starts) == 3


def test_a_failed_reading_is_not_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    original = cockpit.build_live_overview
    calls: list[int] = []

    def fails_once(settings: Any) -> Any:
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("probe failed")
        return original(settings)

    monkeypatch.setattr(cockpit, "build_live_overview", fails_once)

    codes = [asyncio.run(burst(["/api/overview"]))[0][0].status_code for _ in range(2)]

    assert codes == [500, 200]


def test_a_reader_that_gives_up_does_not_cancel_the_others(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    starts = slowed(monkeypatch, "build_live_overview", 0.5)

    async def scenario() -> Any:
        first = asyncio.create_task(cockpit.get_overview())
        second = asyncio.create_task(cockpit.get_overview())
        await asyncio.sleep(0.1)
        first.cancel()
        return await second

    assert asyncio.run(scenario()).mode == "live"
    assert len(starts) == 1
