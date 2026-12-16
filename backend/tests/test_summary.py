"""GET /api/summary.md: demo and live snapshots, alerts and sanitization."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from homelab_cockpit import app as app_module
from homelab_cockpit.summary import parse_backup_time, sanitize

client = TestClient(app_module.app)

# Documentation-only addresses (RFC 5737 / 3849) and domains (RFC 2606).
SECRETS = ("secret-host", "192.0.2.10", "nas.example.org", "Secret Disk Model", "/dev/sda")


@pytest.fixture(autouse=True)
def _no_metrics_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app_module, "_METRICS_CACHE", None)


def _get() -> str:
    resp = client.get("/api/summary.md")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "text/markdown; charset=utf-8"
    assert resp.headers["cache-control"] == "no-store"
    assert resp.headers["x-content-type-options"] == "nosniff"
    return resp.text


def test_demo_briefing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COCKPIT_MODE", "demo")
    text = _get()
    assert text.startswith("# Homelab briefing: ")
    assert "(demo data)" in text
    for section in ("Host", "Disks", "Containers", "Restic backup", "AdGuard Home", "Alerts"):
        assert f"## {section}" in text
    assert "homelab-core" not in text
    assert "/dev/" not in text


def test_live_snapshot_reports_alerts_without_sensitive_data(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    snapshot = tmp_path / "snapshot.json"
    snapshot.write_text(
        json.dumps(
            {
                "generated_at": datetime.now(UTC).isoformat(),
                "host": {
                    "hostname": "secret-host",
                    "cpu_percent": 12.5,
                    "ram_used_gb": 15.8,
                    "ram_total_gb": 16,
                    "cpu_temp_c": 51,
                },
                "containers": [
                    {
                        "name": "nas.example.org\n# injected",
                        "image": "x",
                        "state": "exited",
                        "status": "Exited (1)",
                    }
                ],
                "storage": [
                    {
                        "device": "/dev/sda",
                        "mount": "192.0.2.10:/export",
                        "model": "Secret Disk Model",
                        "used_gb": 96,
                        "total_gb": 100,
                        "used_percent": 96,
                        "smart_status": "FAILED",
                    }
                ],
                "backup": {"status": "degraded", "last_snapshot_at": "2020-01-01T00:00:00Z"},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("COCKPIT_MODE", "live")
    monkeypatch.setenv("SNAPSHOT_PATH", str(snapshot))
    for name in ("ADGUARD_URL", "SIEM_URL", "GPU_OLLAMA_URL"):
        monkeypatch.delenv(name, raising=False)

    text = _get()

    assert "# Homelab briefing: 6 alert(s)" in text
    assert "- CPU: 12.5% (51 °C)" in text
    assert "- 0 of 1 running" in text
    assert "- Not reachable" in text
    assert "- SMART failure on [ip]" in text
    assert "- Restic backup is overdue" in text
    assert "Stopped containers: [host] \\# injected" in text
    assert "\n# injected" not in text
    for secret in SECRETS:
        assert secret not in text


@pytest.mark.parametrize(
    "value",
    [
        "https://user:pw@example.com/x?token=abc",
        "192.0.2.10:/export",
        "2001:db8::1",
        "nas.example.org:/export",
        "not-a-real-token-only-a-long-placeholder-value",
    ],
)
def test_sanitize_redacts(value: str) -> None:
    out = sanitize(f"/mnt/{value}")
    assert value not in out
    assert any(tag in out for tag in ("[url]", "[ip]", "[host]", "[redacted]"))


def test_backup_time_formats() -> None:
    expected = datetime(2026, 12, 13, 3, 0, 12, tzinfo=UTC)
    assert parse_backup_time("Sun 2026-12-13 03:00:12 UTC") == expected
    assert parse_backup_time("2026-12-13T03:00:12+00:00") == expected
    assert parse_backup_time("yesterday") is None
