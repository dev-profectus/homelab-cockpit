"""Action token encodings and HTTP security headers."""

from __future__ import annotations

import secrets
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient

from homelab_cockpit import app as app_mod
from homelab_cockpit.app import API_HEADERS, SECURITY_HEADERS, app


@pytest.fixture(autouse=True)
def _reset_throttle() -> Iterator[None]:
    app_mod._AUTH_FAILURES.clear()
    yield
    app_mod._AUTH_FAILURES.clear()


@pytest.mark.parametrize("mode", ["live", "demo"])
@pytest.mark.parametrize(
    "header",
    ["caf\xe9".encode("latin-1"), b"\xff\xfe", "çã".encode()],
    ids=["latin-1", "high-bytes", "utf-8"],
)
def test_non_ascii_tokens_are_a_401_not_a_500(
    monkeypatch: pytest.MonkeyPatch, mode: str, header: bytes
) -> None:
    monkeypatch.setenv("COCKPIT_MODE", mode)
    monkeypatch.setenv("COCKPIT_ACTION_TOKEN", secrets.token_urlsafe(24))
    client = TestClient(app, raise_server_exceptions=False)
    response = client.post("/api/gpu/wake", headers={"X-Action-Token": header})
    assert response.status_code == 401


def test_a_non_ascii_configured_token_still_works(monkeypatch: pytest.MonkeyPatch) -> None:
    token = "chave-" + secrets.token_hex(8) + "-ção"
    monkeypatch.setenv("COCKPIT_MODE", "demo")
    monkeypatch.setenv("COCKPIT_ACTION_TOKEN", token)
    client = TestClient(app)
    assert (
        client.post("/api/gpu/wake", headers={"X-Action-Token": token.encode()}).status_code == 200
    )
    assert client.post("/api/gpu/wake", headers={"X-Action-Token": b"errado"}).status_code == 401


@pytest.mark.parametrize(
    ("method", "url"),
    [
        ("GET", "/api/health"),
        ("GET", "/api/overview"),
        ("GET", "/api/metrics"),
        ("GET", "/api/summary.md"),
        ("GET", "/api/gpu/status"),
        ("GET", "/api/nope"),
        ("POST", "/api/gpu/wake"),
        ("POST", "/api/overview"),
    ],
)
def test_api_responses_carry_security_headers(
    monkeypatch: pytest.MonkeyPatch, method: str, url: str
) -> None:
    monkeypatch.setenv("COCKPIT_MODE", "live")
    monkeypatch.delenv("COCKPIT_ACTION_TOKEN", raising=False)
    response = TestClient(app).request(method, url)
    for name, value in {**SECURITY_HEADERS, **API_HEADERS}.items():
        assert response.headers.get(name) == value, (url, response.status_code, name)


def test_spa_is_not_framed_but_may_be_cached(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>t</title>", encoding="utf-8")
    probe = FastAPI()
    probe.middleware("http")(app_mod._security_headers)
    probe.mount("/", StaticFiles(directory=str(dist), html=True))
    response = TestClient(probe).get("/")
    assert response.status_code == 200
    for name, value in SECURITY_HEADERS.items():
        assert response.headers.get(name) == value
    assert "no-store" not in response.headers.get("cache-control", "")
