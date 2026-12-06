"""Edge cases for partial/corrupt snapshots, unsafe URLs and the WoL packet builder."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from homelab_cockpit.collectors import read_live_snapshot


def _settings(path: Path) -> SimpleNamespace:
    return SimpleNamespace(snapshot_path=path)


def test_non_utf8_snapshot_raises_no_unhandled_error(tmp_path: Path) -> None:
    snap = tmp_path / "snapshot.json"
    snap.write_bytes(b'{"host": "\xff"}')
    try:
        result = read_live_snapshot(_settings(snap))
    except UnicodeDecodeError:
        pytest.fail("read_live_snapshot must not propagate UnicodeDecodeError")
    assert result == {}
