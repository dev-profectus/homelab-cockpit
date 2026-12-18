"""GET /api/summary.md edge cases: stale or missing snapshots, empty lists, missing fields."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from homelab_cockpit import app as app_module
from homelab_cockpit.demo_data import DEMO_STORE
from homelab_cockpit.summary import BACKUP_MAX_AGE_HOURS, format_summary_markdown

client = TestClient(app_module.app)
NOW = datetime(2026, 12, 17, 12, 0, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _live_without_probes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app_module, "_METRICS_CACHE", None)
    monkeypatch.setenv("COCKPIT_MODE", "live")
    for name in ("ADGUARD_URL", "SIEM_URL", "GPU_OLLAMA_URL", "SOC_STATE_PATH"):
        monkeypatch.delenv(name, raising=False)


def _summary(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, snap: Any | None) -> str:
    path = tmp_path / "snapshot.json"
    if snap is not None:
        path.write_text(snap if isinstance(snap, str) else json.dumps(snap), encoding="utf-8")
    monkeypatch.setenv("SNAPSHOT_PATH", str(path))
    resp = client.get("/api/summary.md")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "text/markdown; charset=utf-8"
    return resp.text


def _fresh(**extra: Any) -> dict[str, Any]:
    return {"generated_at": datetime.now(UTC).isoformat(), **extra}


def _section(text: str, name: str) -> list[str]:
    lines = text.splitlines()
    start = lines.index(f"## {name}") + 1
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("## ")), len(lines))
    return [line for line in lines[start:end] if line]


# --- stale or missing snapshots ---------------------------------------------------------------


def test_stale_snapshot_without_alerts(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    old = (datetime.now(UTC) - timedelta(minutes=10)).isoformat()
    text = _summary(monkeypatch, tmp_path, {"generated_at": old})
    assert text.startswith("# Homelab briefing: stale telemetry\n")
    warning = next(line for line in text.splitlines() if line.startswith("Warning:"))
    age = int(warning.removeprefix("Warning: telemetry snapshot is ").removesuffix("s old."))
    assert 600 <= age < 660
    assert _section(text, "Alerts") == ["- None"]


def test_stale_snapshot_with_alerts_keeps_the_warning(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    old = (datetime.now(UTC) - timedelta(hours=2)).isoformat()
    snap = {
        "generated_at": old,
        "containers": [{"name": "web", "image": "x", "state": "exited", "status": "Exited (1)"}],
    }
    text = _summary(monkeypatch, tmp_path, snap)
    assert text.startswith("# Homelab briefing: 1 alert(s)\n")
    assert "Warning: telemetry snapshot is " in text
    assert _section(text, "Alerts") == ["- Stopped containers: web"]


def test_snapshot_just_under_the_stale_limit_is_healthy(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    recent = (datetime.now(UTC) - timedelta(seconds=60)).isoformat()
    text = _summary(monkeypatch, tmp_path, {"generated_at": recent})
    assert text.startswith("# Homelab briefing: healthy\n")
    assert "Warning:" not in text


@pytest.mark.parametrize(
    "snap",
    [
        None,  # file missing
        "",  # empty file
        "{not json",
        "[1, 2, 3]",  # valid JSON, wrong shape
        {"generated_at": "yesterday"},
        {},
    ],
    ids=["missing", "empty", "invalid-json", "list", "bad-timestamp", "empty-object"],
)
def test_unusable_snapshot_is_reported_as_stale(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, snap: Any
) -> None:
    text = _summary(monkeypatch, tmp_path, snap)
    assert text.startswith("# Homelab briefing: stale telemetry\n")
    assert "Warning: no readable telemetry snapshot." in text
    assert "0s old" not in text
    assert _section(text, "Containers") == ["- 0 of 0 running"]
    assert _section(text, "Disks") == []


def test_naive_timestamp_is_taken_as_utc(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    naive = datetime.now(UTC).replace(tzinfo=None).isoformat()
    text = _summary(monkeypatch, tmp_path, {"generated_at": naive})
    assert text.startswith("# Homelab briefing: healthy\n")


# --- empty container list ---------------------------------------------------------------------


def test_empty_container_list(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    text = _summary(monkeypatch, tmp_path, _fresh(containers=[]))
    assert _section(text, "Containers") == ["- 0 of 0 running"]
    assert "containers:" not in text
    assert text.startswith("# Homelab briefing: healthy\n")


@pytest.mark.parametrize("containers", [None, "web", {"name": "web"}, 42])
def test_container_field_of_wrong_type(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, containers: Any
) -> None:
    text = _summary(monkeypatch, tmp_path, _fresh(containers=containers))
    assert _section(text, "Containers") == ["- 0 of 0 running"]


def test_malformed_containers_are_skipped(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    containers = [
        "not-a-dict",
        {"name": "no-state", "image": "x", "status": "?"},
        {"name": "ok", "image": "x", "state": "running", "status": "Up"},
        {"name": "sick", "image": "x", "state": "running", "status": "Up", "health": "unhealthy"},
    ]
    text = _summary(monkeypatch, tmp_path, _fresh(containers=containers))
    assert _section(text, "Containers") == ["- 2 of 2 running"]
    assert _section(text, "Alerts") == ["- Unhealthy containers: sick"]


def test_state_and_health_are_case_insensitive(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    containers = [
        {"name": "a", "image": "x", "state": "RUNNING", "status": "Up", "health": "Unhealthy"},
        {"name": "b", "image": "x", "state": "Dead", "status": "Dead"},
    ]
    text = _summary(monkeypatch, tmp_path, _fresh(containers=containers))
    assert _section(text, "Containers") == ["- 1 of 2 running"]
    assert _section(text, "Alerts") == [
        "- Unhealthy containers: a",
        "- Stopped containers: b",
    ]


# --- missing or odd fields --------------------------------------------------------------------


def test_missing_host_storage_and_backup(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    text = _summary(monkeypatch, tmp_path, _fresh())
    assert _section(text, "Host") == ["- CPU: 0.0%", "- RAM: 0.0 / 1.0 GB (0%)"]
    assert _section(text, "Disks") == []
    assert _section(text, "Restic backup") == [
        "- Status: unknown",
        "- Last snapshot: none recorded",
    ]
    assert _section(text, "AdGuard Home") == ["- Not reachable"]
    assert text.startswith("# Homelab briefing: healthy\n")


def test_non_numeric_and_out_of_range_host_values(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    host = {"cpu_percent": "n/a", "ram_used_gb": -4, "ram_total_gb": 0, "cpu_temp_c": "hot"}
    text = _summary(monkeypatch, tmp_path, _fresh(host=host))
    # ram_total_gb is clamped to 0.1 so the percentage never divides by zero; an unreadable
    # temperature is unknown and left out, not shown as 0 °C.
    assert _section(text, "Host") == ["- CPU: 0.0%", "- RAM: 0.0 / 0.1 GB (0%)"]


def test_disk_without_temperature_and_unknown_smart(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    storage = [
        {
            "device": "x",
            "mount": "/srv",
            "model": "x",
            "used_gb": 1,
            "total_gb": 10,
            "used_percent": 10,
            "smart_status": "<script>",
        },
        {"device": "x", "mount": "/broken"},  # missing required fields: skipped
    ]
    text = _summary(monkeypatch, tmp_path, _fresh(storage=storage))
    assert _section(text, "Disks") == ["- /srv: 10.0% of 10 GB, SMART unknown"]
    assert "<script>" not in text


def test_backup_with_odd_status_and_unreadable_time(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    backup = {"status": "<b>weird</b>", "last_snapshot_at": "last tuesday"}
    text = _summary(monkeypatch, tmp_path, _fresh(backup=backup))
    assert _section(text, "Restic backup") == [
        "- Status: unknown",
        "- Last snapshot: none recorded",
    ]
    assert _section(text, "Alerts") == ["- Restic backup timestamp is unreadable"]
    assert "weird" not in text


# --- deterministic thresholds -----------------------------------------------------------------


def _overview(**update: Any):
    return DEMO_STORE.get_overview().model_copy(update=update, deep=True)


def test_backup_age_limit_is_exclusive() -> None:
    base = _overview()
    at_limit = (NOW - timedelta(hours=BACKUP_MAX_AGE_HOURS)).isoformat()
    over = (NOW - timedelta(hours=BACKUP_MAX_AGE_HOURS, seconds=1)).isoformat()

    within = base.model_copy(
        update={
            "backup": base.backup.model_copy(
                update={"status": "healthy", "last_snapshot_at": at_limit}
            )
        }
    )
    late = base.model_copy(
        update={
            "backup": base.backup.model_copy(update={"status": "healthy", "last_snapshot_at": over})
        }
    )

    assert "overdue" not in format_summary_markdown(within, now=NOW)
    assert "- Restic backup is overdue (last run 26h ago)" in format_summary_markdown(late, now=NOW)


def test_no_disks_no_containers_in_demo_overview() -> None:
    text = format_summary_markdown(_overview(containers=[], storage=[]), now=NOW)
    assert "Generated 2026-12-17T12:00:00Z (demo data)" in text
    assert _section(text, "Disks") == []
    assert _section(text, "Containers") == ["- 0 of 0 running"]
    assert text.endswith("\n") and not text.endswith("\n\n")
