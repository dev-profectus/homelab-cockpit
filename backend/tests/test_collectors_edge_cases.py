"""Edge cases for partial/corrupt snapshots, unsafe URLs and the WoL packet builder."""

from __future__ import annotations

import math
import socket
from pathlib import Path
from types import SimpleNamespace

import pytest

from homelab_cockpit import collectors
from homelab_cockpit.collectors import (
    _http_get_json,
    _safe_float,
    _safe_int,
    parse_backup,
    parse_containers,
    parse_storage,
    read_live_snapshot,
    send_wol_magic_packet,
)


def _settings(path: Path) -> SimpleNamespace:
    return SimpleNamespace(snapshot_path=path)


@pytest.mark.parametrize(
    "content",
    [
        "",
        '{"containers": [',  # collector killed mid-write
        "[1, 2]",
        "null",
        '"text"',
    ],
)
def test_corrupt_or_partial_snapshot_reads_as_empty(tmp_path: Path, content: str) -> None:
    snap = tmp_path / "snapshot.json"
    snap.write_text(content, encoding="utf-8")
    assert read_live_snapshot(_settings(snap)) == {}


def test_missing_snapshot_and_directory_path_read_as_empty(tmp_path: Path) -> None:
    assert read_live_snapshot(_settings(tmp_path / "absent.json")) == {}
    assert read_live_snapshot(_settings(tmp_path)) == {}


def test_non_utf8_snapshot_raises_no_unhandled_error(tmp_path: Path) -> None:
    snap = tmp_path / "snapshot.json"
    snap.write_bytes(b'{"host": "\xff"}')
    try:
        result = read_live_snapshot(_settings(snap))
    except UnicodeDecodeError:
        pytest.fail("read_live_snapshot must not propagate UnicodeDecodeError")
    assert result == {}


@pytest.mark.parametrize("value", [None, "x", 5, {"a": 1}])
def test_non_list_sections_parse_as_empty(value: object) -> None:
    snap = {"containers": value, "storage": value}
    assert parse_containers(snap) == []
    assert parse_storage(snap) == []


@pytest.mark.parametrize(
    ("backup", "status", "last"),
    [
        (None, "unknown", None),
        ("healthy", "unknown", None),  # not a mapping
        ({}, "unknown", None),
        ({"status": "healthy", "last_snapshot_at": 1765000000}, "healthy", "1765000000"),
    ],
)
def test_backup_section_partial_shapes(backup: object, status: str, last: str | None) -> None:
    result = parse_backup({"backup": backup})
    assert (result.status, result.last_snapshot_at) == (status, last)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("42.5", 42.5),
        (None, 0.0),
        ("bad", 0.0),
        ("inf", 0.0),
        ("-inf", 0.0),
        ("nan", 0.0),
        (True, 0.0),
        (250, 100.0),
    ],
)
def test_safe_float_clamps_and_defaults(value: object, expected: float) -> None:
    result = _safe_float(value, min_val=0.0, max_val=100.0)
    assert math.isfinite(result)
    assert result == expected


@pytest.mark.parametrize(("value", "expected"), [("7", 7), (3.9, 3), (None, -1), ("x", -1)])
def test_safe_int_defaults(value: object, expected: int) -> None:
    assert _safe_int(value, default=-1) == expected


@pytest.mark.parametrize(
    "url",
    ["", "file:///etc/passwd", "ftp://example.com/x", "gopher://h/", "http://", "javascript:x"],
)
def test_http_get_json_refuses_unsafe_urls_without_io(
    monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    def _no_io(*_a: object, **_kw: object) -> None:
        raise AssertionError("no connection must be attempted")

    monkeypatch.setattr(collectors.http.client, "HTTPConnection", _no_io)
    monkeypatch.setattr(collectors.http.client, "HTTPSConnection", _no_io)
    assert _http_get_json(url) is None


@pytest.mark.parametrize(
    "mac",
    ["", "AA:BB:CC:DD:EE", "AA:BB:CC:DD:EE:FF:00", "GG:BB:CC:DD:EE:FF", "AABBCCDDEEFF", "AA:BB"],
)
def test_wol_rejects_malformed_macs(mac: str) -> None:
    with pytest.raises(ValueError):
        send_wol_magic_packet(mac, "192.0.2.255")


def test_wol_packet_is_102_bytes_with_sixteen_repetitions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[tuple[bytes, tuple[str, int]]] = []

    class FakeSocket:
        def __init__(self, *_a: object) -> None: ...
        def __enter__(self) -> FakeSocket:
            return self
        def __exit__(self, *_a: object) -> None: ...
        def setsockopt(self, *_a: object) -> None: ...
        def sendto(self, data: bytes, addr: tuple[str, int]) -> None:
            sent.append((data, addr))

    monkeypatch.setattr(collectors.socket, "socket", FakeSocket)
    send_wol_magic_packet("02-00-5e-10-00-01", "192.0.2.255")
    ((packet, addr),) = sent
    assert addr == ("192.0.2.255", 9)
    assert len(packet) == 102
    assert packet[:6] == b"\xff" * 6
    assert packet[6:] == bytes.fromhex("02005e100001") * 16
    assert socket.AF_INET  # real socket module untouched outside the patch
