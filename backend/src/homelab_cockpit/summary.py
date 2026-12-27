"""Operational briefing in Markdown, meant to be pasted or sent elsewhere.

Hostname, OS, device names, disk models, backup target and GPU details are never
included, and every free-text value is redacted and escaped. The alert rules
mirror the dashboard banner (``frontend/src/components/AlertsBanner.tsx``).
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

from homelab_cockpit.models import Alert, OverviewResponse

DISK_USAGE_LIMIT = 85.0
DISK_USAGE_CRITICAL = 95.0
RAM_USAGE_LIMIT = 90.0
RAM_USAGE_CRITICAL = 97.0
BACKUP_MAX_AGE_HOURS = 26.0
BACKUP_CRITICAL_AGE_HOURS = 48.0
# Names come from the snapshot: the patterns below take quadratic time on a huge one.
MAX_TEXT_LEN = 200
MAX_LISTED_NAMES = 20

_REDACTIONS = tuple(
    (re.compile(pattern, re.IGNORECASE), replacement)
    for pattern, replacement in (
        (r"\b[a-z][a-z0-9+.-]*://\S+", "[url]"),
        (r"\S+@\S+", "[redacted]"),
        (r"\b(?:\d{1,3}\.){3}\d{1,3}(?:/\d{1,2})?(?::\d+)?(?::\S*)?", "[ip]"),
        (r"(?<![\w:])(?:[0-9a-f]{0,4}:){2,7}[0-9a-f]{0,4}(?![\w:])", "[ip]"),
        (r"\b(?:[a-z0-9-]+\.)+[a-z]{2,}(?::\S*)?", "[host]"),
        (r"[a-z0-9+=_-]{32,}", "[redacted]"),
    )
)
_MARKDOWN = re.compile(r"[\\`*_<>|#~&]|\[(?!url\]|ip\]|host\]|redacted\])")
_SYSTEMD_TIME = re.compile(r"(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2})( UTC)?")


def sanitize(value: str) -> str:
    """Remove addresses and token-like strings, then neutralize Markdown and line breaks."""
    text = " ".join("".join(ch if ch.isprintable() else " " for ch in value[:MAX_TEXT_LEN]).split())
    for pattern, replacement in _REDACTIONS:
        text = pattern.sub(replacement, text)
    return _MARKDOWN.sub(lambda m: "\\" + m.group(0), text).replace("@", "")


def parse_backup_time(value: str) -> datetime | None:
    """Read ISO-8601 or the systemd form; a time without a zone is taken as server local time."""
    match = _SYSTEMD_TIME.search(value)
    if match:
        value = f"{match[1]}T{match[2]}{'+00:00' if match[3] else ''}"
    try:
        return datetime.fromisoformat(value).astimezone(UTC)
    except (ValueError, OverflowError, OSError):  # year 1 or 9999 shifted out of range
        return None


def _ram_percent(overview: OverviewResponse) -> float:
    return overview.host.ram_used_gb / overview.host.ram_total_gb * 100


def collect_alerts(overview: OverviewResponse, now: datetime) -> list[Alert]:
    """Every real problem in the snapshot, with messages that are already safe to print."""
    alerts: list[Alert] = []

    def add(alert_id: str, severity: str, message: str) -> None:
        alerts.append(Alert(id=alert_id, severity=severity, message=message))

    if overview.snapshot_stale:
        add("snapshot-stale", "warning", "Host telemetry snapshot is missing or stale")
    for disk in overview.storage:
        mount = sanitize(disk.mount)
        if disk.smart_status.upper() == "FAILED":
            add(f"smart-{mount}", "critical", f"SMART failure on {mount}")
        if disk.used_percent > DISK_USAGE_LIMIT:
            severity = "critical" if disk.used_percent > DISK_USAGE_CRITICAL else "warning"
            add(f"disk-{mount}", severity, f"Disk {mount} is {disk.used_percent:.1f}% full")
    ram = _ram_percent(overview)
    if ram > RAM_USAGE_LIMIT:
        severity = "critical" if ram > RAM_USAGE_CRITICAL else "warning"
        add("ram", severity, f"Memory usage at {ram:.0f}%")

    if overview.backup.status == "degraded":
        add("backup-failed", "critical", "The last Restic backup run failed")
    if overview.backup.last_snapshot_at:
        taken = parse_backup_time(overview.backup.last_snapshot_at)
        if taken is None:
            add("backup-unreadable", "warning", "Restic backup timestamp is unreadable")
        elif (hours := (now - taken).total_seconds() / 3600) > BACKUP_MAX_AGE_HOURS:
            severity = "critical" if hours > BACKUP_CRITICAL_AGE_HOURS else "warning"
            add("backup-late", severity, f"Restic backup is overdue (last run {int(hours)}h ago)")

    for alert_id, severity, label, names in (
        (
            "containers-unhealthy",
            "critical",
            "Unhealthy",
            [c.name for c in overview.containers if c.health.lower() == "unhealthy"],
        ),
        (
            "containers-stopped",
            "warning",
            "Stopped",
            [c.name for c in overview.containers if c.state.lower() in ("exited", "dead")],
        ),
    ):
        if names:
            listed = ", ".join(sanitize(n) for n in names[:MAX_LISTED_NAMES])
            if len(names) > MAX_LISTED_NAMES:
                listed += f" and {len(names) - MAX_LISTED_NAMES} more"
            add(alert_id, severity, f"{label} containers: {listed}")

    if (count := overview.soc.active_cooldown_alerts) > 0:
        add("soc", "critical", f"Mini-SOC has {count} active HIGH/CRITICAL alert(s)")
    return alerts


def format_summary_markdown(overview: OverviewResponse, now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    host = overview.host
    # A stale snapshot has its own warning line at the top.
    alerts = [a.message for a in collect_alerts(overview, now) if a.id != "snapshot-stale"]
    if alerts:
        verdict = f"{len(alerts)} alert(s)"
    else:
        verdict = "stale telemetry" if overview.snapshot_stale else "healthy"
    demo = " (demo data)" if overview.mode == "demo" else ""
    lines = [f"# Homelab briefing: {verdict}", "", f"Generated {now:%Y-%m-%dT%H:%M:%SZ}{demo}"]
    if overview.snapshot_stale:
        # Stale means older than 120 s, so an age of 0 is a missing or unreadable snapshot.
        lines.append(
            f"Warning: telemetry snapshot is {overview.snapshot_age_seconds}s old."
            if overview.snapshot_age_seconds > 0
            else "Warning: no readable telemetry snapshot."
        )

    temp = "" if host.cpu_temp_c is None else f" ({host.cpu_temp_c:.0f} °C)"
    lines += [
        "",
        "## Host",
        f"- CPU: {host.cpu_percent:.1f}%{temp}",
        f"- RAM: {host.ram_used_gb:.1f} / {host.ram_total_gb:.1f} GB "
        f"({_ram_percent(overview):.0f}%)",
        "",
        "## Disks",
    ]
    for disk in overview.storage:
        smart = disk.smart_status if disk.smart_status in ("PASSED", "FAILED") else "unknown"
        disk_temp = "" if disk.temp_c is None else f", {disk.temp_c} °C"
        lines.append(
            f"- {sanitize(disk.mount)}: {disk.used_percent:.1f}% of {disk.total_gb:.0f} GB, "
            f"SMART {smart}{disk_temp}"
        )

    running = sum(1 for c in overview.containers if c.state.lower() == "running")
    backup = overview.backup
    status = backup.status if backup.status in ("healthy", "degraded") else "unknown"
    taken = parse_backup_time(backup.last_snapshot_at) if backup.last_snapshot_at else None
    last = f"{taken:%Y-%m-%dT%H:%M:%SZ}" if taken else "none recorded"
    adguard = overview.adguard
    dns = (
        f"- {adguard.total_queries} queries, {adguard.blocked_percent:.1f}% blocked"
        if adguard.reachable
        else "- Not reachable"
    )
    lines += [
        "",
        "## Containers",
        f"- {running} of {len(overview.containers)} running",
        "",
        "## Restic backup",
        f"- Status: {status}",
        f"- Last snapshot: {last}",
        "",
        "## AdGuard Home",
        dns,
        "",
        "## Alerts",
        *([f"- {alert}" for alert in alerts] or ["- None"]),
    ]
    return "\n".join(lines) + "\n"
