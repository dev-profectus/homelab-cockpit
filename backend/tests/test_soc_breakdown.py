"""The per-rule Mini-SOC breakdown read from the shipper's state file."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from homelab_cockpit.collectors import read_soc_status
from homelab_cockpit.config import load_settings
from homelab_cockpit.soc_rules import SEVERITY_ORDER, SOC_RULES

# Documentation address (RFC 5737): it must never leave the state file.
ATTACKER = "198.51.100.77"


@pytest.fixture
def live(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("COCKPIT_MODE", "live")
    monkeypatch.setenv("SOC_STATE_PATH", str(tmp_path / "soc-state.json"))
    monkeypatch.delenv("SIEM_URL", raising=False)
    return tmp_path


def write_cooldowns(folder: Path, cooldowns: dict[str, object]) -> None:
    (folder / "soc-state.json").write_text(json.dumps({"cooldowns": cooldowns}), encoding="utf-8")


def test_soc_breakdown_groups_by_rule_worst_first(live: Path) -> None:
    now = time.time()
    write_cooldowns(
        live,
        {
            f"LS001|{ATTACKER}|": now - 100,
            "LS001|203.0.113.9|": now - 10,
            f"LS002|{ATTACKER}|admin-user": now - 50,
            f"LS003|{ATTACKER}|": now - 20,
            "LS999|x|y": now,
            f"<script>|{ATTACKER}": now,
            f"LS007|{ATTACKER}|": now - 7200,  # expired
            f"LS009|{ATTACKER}|": "not-a-time",
        },
    )
    soc = read_soc_status(load_settings())
    assert [(a.rule_id, a.severity, a.count) for a in soc.alerts] == [
        ("LS002", "CRITICAL", 1),
        ("LS001", "HIGH", 2),
        ("LS003", "MEDIUM", 1),
        ("OTHER", "UNKNOWN", 2),
    ]
    assert soc.active_cooldown_alerts == sum(a.count for a in soc.alerts) == 6
    dumped = soc.model_dump_json()
    for private in (ATTACKER, "203.0.113.9", "admin-user", "<script>", "LS999"):
        assert private not in dumped


def test_soc_without_a_state_file_has_no_alerts(live: Path) -> None:
    assert read_soc_status(load_settings()).alerts == []


def test_every_rule_has_a_sortable_severity() -> None:
    assert {severity for severity, _ in SOC_RULES.values()} <= set(SEVERITY_ORDER)
