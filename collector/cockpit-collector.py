#!/usr/bin/env python3
"""Read-only host telemetry collector for Homelab Cockpit.

Runs on the Linux host via a systemd timer and writes an atomic JSON snapshot
(0644) mounted read-only into the non-root web container, eliminating any need
to expose /var/run/docker.sock to the web application.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

OUTPUT_PATH = Path(os.getenv("COCKPIT_SNAPSHOT_OUT", "/var/lib/homelab-cockpit/snapshot.json"))
BACKUP_UNIT = os.getenv("COCKPIT_BACKUP_UNIT", "homelab-backup.service")
DISKS_SPEC = os.getenv("COCKPIT_DISKS", "/dev/sdb:/:SSD OS,/dev/sda:/dados:HDD Data")
DEVICE_PATH_RE = re.compile(r"^/dev/[A-Za-z0-9._-]+$")
UNIT_NAME_RE = re.compile(r"^[A-Za-z0-9@._:-]+$")


def _read_cpu_percent() -> float:
    """Measure host CPU utilization over a 0.3s window via /proc/stat."""
    def sample() -> tuple[int, int]:
        line = Path("/proc/stat").read_text(encoding="utf-8").splitlines()[0]
        parts = [int(x) for x in line.split()[1:]]
        idle = parts[3] + (parts[4] if len(parts) > 4 else 0)
        return sum(parts), idle

    try:
        t1, i1 = sample()
        time.sleep(0.3)
        t2, i2 = sample()
        dt = max(t2 - t1, 1)
        di = max(i2 - i1, 0)
        return round((1.0 - (di / dt)) * 100.0, 1)
    except (OSError, IndexError, ValueError):
        return 0.0


def _read_ram_gb() -> tuple[float, float]:
    """Read used and total RAM in GiB from /proc/meminfo."""
    mem: dict[str, int] = {}
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                mem[k.strip()] = int(v.strip().split()[0])
    except (OSError, ValueError):
        return 0.0, 1.0

    total_kb = mem.get("MemTotal", 1024 * 1024)
    avail_kb = mem.get("MemAvailable", total_kb)
    used_kb = max(total_kb - avail_kb, 0)
    return round(used_kb / (1024 * 1024), 1), round(total_kb / (1024 * 1024), 1)


def _read_uptime() -> str:
    """Format host uptime from /proc/uptime."""
    try:
        secs = int(float(Path("/proc/uptime").read_text(encoding="utf-8").split()[0]))
    except (OSError, ValueError):
        return "unknown"
    days, rem = divmod(secs, 86400)
    hours, rem = divmod(rem, 3600)
    mins = rem // 60
    return f"{days}d {hours:02d}h {mins:02d}m"


def _read_os_name() -> str:
    """Read PRETTY_NAME from /etc/os-release."""
    try:
        for line in Path("/etc/os-release").read_text(encoding="utf-8").splitlines():
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return "Linux"


def _read_cpu_temp() -> float | None:
    """Read package temperature in Celsius from /sys/class/thermal."""
    thermal_root = Path("/sys/class/thermal")
    if not thermal_root.is_dir():
        return None
    fallback: float | None = None
    for zone in sorted(thermal_root.glob("thermal_zone*")):
        try:
            ztype = (zone / "type").read_text(encoding="utf-8").strip()
            temp_c = int((zone / "temp").read_text(encoding="utf-8").strip()) / 1000.0
            if not (5.0 <= temp_c <= 115.0):
                continue
            if ztype == "x86_pkg_temp":
                return round(temp_c, 1)
            fallback = round(temp_c, 1) if fallback is None else max(fallback, round(temp_c, 1))
        except (OSError, ValueError):
            continue
    return fallback


def _read_battery() -> tuple[int | None, int | None]:
    """Read laptop UPS battery capacity and charge threshold if present."""
    bat_dir = Path("/sys/class/power_supply/BAT0")
    if not bat_dir.is_dir():
        return None, None
    cap: int | None = None
    limit: int | None = None
    try:
        cap = int((bat_dir / "capacity").read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        cap = None
    try:
        limit = int(
            (bat_dir / "charge_control_end_threshold").read_text(encoding="utf-8").strip()
        )
    except (OSError, ValueError):
        limit = None
    return cap, limit


def _read_containers() -> list[dict[str, Any]]:
    """Collect Docker container status via CLI without mounting docker.sock in web app."""
    docker_bin = shutil.which("docker")
    if not docker_bin:
        return []
    try:
        proc = subprocess.run(
            [docker_bin, "ps", "-a", "--format", "{{json .}}"],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if proc.returncode != 0:
        return []

    containers: list[dict[str, Any]] = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        status_str = str(item.get("Status", ""))
        health = "none"
        if "(healthy)" in status_str:
            health = "healthy"
        elif "(unhealthy)" in status_str:
            health = "unhealthy"
        elif "(starting)" in status_str:
            health = "starting"
        containers.append(
            {
                "name": str(item.get("Names", "")),
                "image": str(item.get("Image", "")),
                "state": str(item.get("State", "unknown")),
                "status": status_str,
                "health": health,
            }
        )
    containers.sort(key=lambda c: c["name"])
    return containers


def _read_smart(device: str) -> tuple[str, int | None, str | None]:
    """Query SMART health, temperature, and model via smartctl JSON output."""
    smartctl_bin = shutil.which("smartctl")
    if not smartctl_bin or not DEVICE_PATH_RE.match(device) or not Path(device).exists():
        return "UNKNOWN", None, None
    try:
        proc = subprocess.run(
            [smartctl_bin, "-i", "-H", "-A", "-j", device],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return "UNKNOWN", None, None
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return "UNKNOWN", None, None

    passed = data.get("smart_status", {}).get("passed")
    status = "PASSED" if passed is True else ("FAILED" if passed is False else "UNKNOWN")
    temp = data.get("temperature", {}).get("current")
    temp_c = int(temp) if isinstance(temp, (int, float)) else None
    model = data.get("model_name")
    return status, temp_c, str(model) if model else None


def _read_storage() -> list[dict[str, Any]]:
    """Collect mount usage and SMART status for configured disks."""
    disks: list[dict[str, Any]] = []
    for entry in DISKS_SPEC.split(","):
        parts = [p.strip() for p in entry.split(":")]
        if len(parts) < 2:
            continue
        dev, mount = parts[0], parts[1]
        fallback_model = parts[2] if len(parts) > 2 else dev
        if not Path(mount).exists():
            continue
        usage = shutil.disk_usage(mount)
        total_gb = round(usage.total / (1024**3), 1)
        used_gb = round(usage.used / (1024**3), 1)
        used_pct = round((usage.used / max(usage.total, 1)) * 100.0, 1)
        smart_status, temp_c, smart_model = _read_smart(dev)
        disks.append(
            {
                "device": dev,
                "mount": mount,
                "model": smart_model or fallback_model,
                "used_gb": used_gb,
                "total_gb": total_gb,
                "used_percent": used_pct,
                "temp_c": temp_c,
                "smart_status": smart_status,
            }
        )
    return disks


def _iso_timestamp(systemd_value: str) -> str | None:
    """Convert systemd's "Sun 2026-12-13 03:00:12 UTC" to ISO-8601 for the dashboard."""
    if not systemd_value:
        return None
    try:
        parsed = datetime.strptime(systemd_value.partition(" ")[2], "%Y-%m-%d %H:%M:%S UTC")
    except ValueError:
        return systemd_value
    return parsed.replace(tzinfo=UTC).isoformat()


def _read_backup_status() -> dict[str, Any]:
    """Read last systemd backup service exit result and timestamp."""
    systemctl_bin = shutil.which("systemctl")
    if not systemctl_bin or not UNIT_NAME_RE.match(BACKUP_UNIT):
        return {"status": "unknown", "last_snapshot_at": None}
    try:
        proc = subprocess.run(
            [
                systemctl_bin,
                "show",
                BACKUP_UNIT,
                "--property=Result,ExecMainExitTimestamp",
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
            # systemctl formats timestamps in the caller's zone; zone names are ambiguous.
            env={**os.environ, "TZ": "UTC", "LC_ALL": "C"},
        )
    except (OSError, subprocess.SubprocessError):
        return {"status": "unknown", "last_snapshot_at": None}
    props: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            props[k.strip()] = v.strip()

    result = props.get("Result", "")
    ts = props.get("ExecMainExitTimestamp", "")
    if result == "success" and ts:
        status = "healthy"
    elif result and result != "success":
        status = "degraded"
    else:
        status = "unknown"
    return {"status": status, "last_snapshot_at": _iso_timestamp(ts)}


def main() -> int:
    ram_used, ram_total = _read_ram_gb()
    bat_pct, bat_cap = _read_battery()

    snapshot = {
        "generated_at": datetime.now(UTC).isoformat(),
        "host": {
            "hostname": socket.gethostname(),
            "os_name": _read_os_name(),
            "uptime_human": _read_uptime(),
            "cpu_percent": _read_cpu_percent(),
            "ram_used_gb": ram_used,
            "ram_total_gb": ram_total,
            "cpu_temp_c": _read_cpu_temp(),
            "battery_percent": bat_pct,
            "battery_limit_percent": bat_cap,
        },
        "containers": _read_containers(),
        "storage": _read_storage(),
        "backup": _read_backup_status(),
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(OUTPUT_PATH.parent), prefix=".snapshot-", suffix=".tmp"
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(snapshot, fh, indent=2)
        os.chmod(tmp_path, 0o644)
        os.replace(tmp_path, OUTPUT_PATH)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
