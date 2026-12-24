"""The wake button's token throttle and cooldown under pressure."""

from __future__ import annotations

import re
import threading
import time
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from homelab_cockpit import app as cockpit
from homelab_cockpit.config import load_settings

client = TestClient(cockpit.app, raise_server_exceptions=False)
AUTH = {"X-Action-Token": "right"}


@pytest.fixture(autouse=True)
def live_box(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COCKPIT_MODE", "live")
    monkeypatch.setenv("COCKPIT_ACTION_TOKEN", "right")
    monkeypatch.setenv("GPU_WOL_MAC", "-".join(["02"] + ["00"] * 5))
    monkeypatch.setenv("SNAPSHOT_PATH", str(tmp_path / "snapshot.json"))
    monkeypatch.delenv("GPU_OLLAMA_URL", raising=False)
    monkeypatch.setattr(cockpit, "_LAST_WOL_AT", 0.0)
    cockpit._AUTH_FAILURES.clear()
    yield
    cockpit._AUTH_FAILURES.clear()


def test_a_burst_of_guesses_gets_no_more_than_the_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    compare = cockpit._token_matches

    def slow_compare(provided: str | None, expected: str) -> bool:
        time.sleep(0.02)  # long enough for every request to pass an unlocked check
        return compare(provided, expected)

    monkeypatch.setattr(cockpit, "_token_matches", slow_compare)
    settings = load_settings()
    codes: list[int] = []

    def guess() -> None:
        try:
            cockpit._verify_action_token(settings, "wrong")
        except HTTPException as error:
            codes.append(error.status_code)

    threads = [threading.Thread(target=guess) for _ in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(codes) == [401] * 5 + [429] * 15


def test_a_packet_that_was_not_sent_starts_no_cooldown(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_network(mac: str, broadcast: str) -> None:
        raise OSError("network is unreachable")

    monkeypatch.setattr(cockpit, "send_wol_magic_packet", no_network)
    assert client.post("/api/gpu/wake", headers=AUTH).status_code == 500

    monkeypatch.setattr(cockpit, "send_wol_magic_packet", lambda mac, broadcast: None)
    assert client.post("/api/gpu/wake", headers=AUTH).status_code == 200
    assert client.post("/api/gpu/wake", headers=AUTH).status_code == 429


def test_the_token_of_the_example_file_opens_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    example = Path(__file__).resolve().parents[2] / ".env.example"
    [token] = re.findall(r"^COCKPIT_ACTION_TOKEN=(.+)$", example.read_text("utf-8"), re.MULTILINE)
    monkeypatch.setenv("COCKPIT_ACTION_TOKEN", token)
    monkeypatch.setattr(cockpit, "send_wol_magic_packet", lambda *_args: pytest.fail("sent"))

    reply = client.post("/api/gpu/wake", headers={"X-Action-Token": token})

    assert reply.status_code == 503
    assert "COCKPIT_ACTION_TOKEN is not configured" in reply.json()["detail"]
