# Homelab Cockpit

[![CI & Security](https://github.com/dev-profectus/homelab-cockpit/actions/workflows/ci.yml/badge.svg)](https://github.com/dev-profectus/homelab-cockpit/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/FastAPI-Python_3.13-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React_19-TypeScript_%2B_Tailwind_v4-38BDF8?style=flat-square&logo=react&logoColor=white)](https://react.dev/)
[![GHCR](https://img.shields.io/badge/Container-GHCR_Non--Root-2496ED?style=flat-square&logo=docker&logoColor=white)](https://github.com/dev-profectus/homelab-cockpit/pkgs/container/homelab-cockpit)
[![License: MIT](https://img.shields.io/badge/License-MIT-2EA44F?style=flat-square)](LICENSE)

A security-first **Homelab Control Panel** built with **FastAPI** and **React + TypeScript + Tailwind CSS**, designed to monitor containers, SMART disk health, encrypted Restic backups, AdGuard Home DNS filtering, Mini-SOC (`log-sentinel`) alerts, and on-demand RTX GPU Wake-on-LAN — **without mounting `/var/run/docker.sock` inside the web container**.

---

![Homelab Cockpit Demo](docs/demo-dashboard.png)

---

## Security-First Architecture

```mermaid
flowchart LR
    Host["Ubuntu Host Collector<br/>(systemd timer -> 0644 JSON)"] -->|":ro bind mount"| App["homelab-cockpit<br/>Non-Root UID 10001 | read_only<br/>cap_drop ALL | 0 docker.sock"]
    SOC["log-sentinel Mini-SIEM<br/>(:8095 + shipper state :ro)"] --> App
    AG["AdGuard Home API<br/>(/control/stats)"] --> App
    App -->|"UDP WoL Magic Packet<br/>(X-Action-Token fail-closed)"| GPU["RTX 3080 GPU Worker<br/>(Ollama /api/ps + Auto-Sleep)"]
    Caddy["Caddy Internal HTTPS<br/>(remote_ip allowlist)"] --> App
```

- **Zero Docker Socket Exposure:** Avoids CIS/CWE `CG005` completely — the web container only reads an atomic `:ro` JSON snapshot produced by [`collector/cockpit-collector.py`](collector/cockpit-collector.py).
- **100/100 Hardened Compose:** [`docker-compose.example.yml`](docker-compose.example.yml) passes [`compose-guard`](https://github.com/dev-profectus/compose-guard) (`read_only: true`, `cap_drop: ALL`, `no-new-privileges`, loopback binding, memory cap, healthcheck).
- **Fail-Closed Mutating Actions:** In `live` mode, `POST /api/gpu/wake` refuses execution (`503`) unless `COCKPIT_ACTION_TOKEN` is set and matched via constant-time `hmac.compare_digest`.

---

## Instant Interactive Demo (1 Command)

Try the full dashboard locally with simulated telemetry and interactive GPU Wake-on-LAN:

```bash
docker run --rm -p 8097:8000 ghcr.io/dev-profectus/homelab-cockpit:1.7.1
```

Open `http://127.0.0.1:8097` in your browser.

### Health Alerts & Auto-Refresh

A banner appears above the dashboard only when something is wrong, critical alerts first: SMART failure, disk usage above 85%, memory above 90%, a failed or overdue (> 26 h) Restic backup, and `unhealthy` or `exited` containers. A healthy system shows nothing.

The header selector polls every `15s` (default), `30s`, `60s` or not at all (`Paused`), remembered in the browser's `localStorage`.

In `live` mode, redeploy [`collector/cockpit-collector.py`](collector/cockpit-collector.py) with this release: it now reports the backup time as ISO-8601 UTC.

### Container Search & Keyboard Shortcuts

- **Search** the Docker container list instantly by name or image (case-insensitive).
- **Status pills** — `All`, `Running` and `Unhealthy / Stopped` (not running, or healthcheck `unhealthy`) — show live counts for the current search.
- **Sorting** by name (A–Z, default), problems first (`unhealthy`, then not running) or longest uptime, combined with the search and pills. Uptime is read from Docker's status text.

| Key | Action |
| :--- | :--- |
| `R` | Refresh telemetry now |
| `/` | Focus the container search |
| `E` | Export the current snapshot as JSON |
| `?` | Show or hide the shortcuts help (also the `?` button in the header) |
| `Esc` | Close the shortcuts help |

Shortcuts are ignored while typing in a text field and when combined with `Ctrl`/`Cmd`/`Alt`.

### Markdown Summary & Compact View

- **Copy MD** (header) copies a health summary: CPU, RAM, disks, Restic backup, container counts and active alerts. Hostname, backup target and device details are left out, and addresses, URLs and token-like strings are redacted. Alerts name the affected containers, so read it before sharing outside your team.
- On plain HTTP, where browsers refuse the async clipboard, **Copy MD** falls back to a hidden text field; the button shows `Copied` or `Copy failed` for 2.5 s, then `Copy MD` again. If a later refresh fails, the last snapshot stays on screen and is still the one copied.
- **Compact** tightens spacing and table rows; the choice is remembered in the browser's `localStorage`.

---

## Markdown Briefing

```bash
curl http://127.0.0.1:8097/api/summary.md
```

`GET /api/summary.md` returns a short report of the current snapshot: overall state, CPU, RAM and temperatures, disks, running containers, Restic backup, AdGuard Home and active alerts. It leaves out the hostname, OS, device names, disk models and backup target, and redacts addresses, URLs and token-like strings. Alerts name the affected containers and mounts. Like the other read endpoints it has no authentication, so keep the cockpit on a private network.

Output in demo mode (`COCKPIT_MODE=demo`):

```markdown
# Homelab briefing: healthy

Generated 2026-12-17T22:16:44Z (demo data)

## Host
- CPU: 11.4% (47 °C)
- RAM: 5.2 / 15.4 GB (34%)

## Disks
- /: 33.9% of 98 GB, SMART PASSED, 25 °C
- /data: 23.9% of 916 GB, SMART PASSED, 26 °C

## Containers
- 12 of 12 running

## Restic backup
- Status: healthy
- Last snapshot: 2026-12-17T22:16:44Z

## AdGuard Home
- 42815 queries, 22.5% blocked

## Alerts
- None
```

Degraded input never fails the request (always `200`, `text/markdown; charset=utf-8`, `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`):

| Situation | Briefing |
| :--- | :--- |
| Snapshot older than 120 s | Title `stale telemetry` (or the alert count) and a `Warning: telemetry snapshot is Ns old.` line |
| Snapshot missing, empty, invalid JSON or with an unreadable `generated_at` | Treated as stale; empty `Disks` and `- 0 of 0 running` |
| `containers` empty, not a list or with malformed entries | Malformed entries are skipped; counts use the valid ones |
| `host`, `storage` or `backup` missing | Defaults (`0.0%`, no disks, `Status: unknown`, `none recorded`) |
| Unknown SMART or backup status | Printed as `unknown`, never echoed |
| AdGuard Home not configured or down | `- Not reachable` |

The dashboard's **Copy MD** builds the same kind of summary in the browser (title `Homelab health:`) from the snapshot on screen, so it works without a second request.

---

## Active Alerts
```bash
curl http://127.0.0.1:8097/api/alerts
```
The dashboard's alert rules as JSON, critical first: `count`, `critical` and `alerts` (`id`, `severity`, `message`). Warnings and criticals cover SMART failure, disk over 85% (critical over 95%), RAM over 90% (critical over 97%), a failed or overdue backup, unhealthy (critical) or stopped containers, a missing or stale snapshot, and HIGH/CRITICAL Mini-SOC alerts in cooldown (critical). Messages hold no hostnames, device names, addresses or secrets. It shares the 10-second cache of `/api/metrics`, so polling adds no probes.

---

## Recent Trend
```bash
curl http://127.0.0.1:8097/api/history
```
CPU, RAM, fullest-disk and DNS-block percentages, oldest first; the dashboard draws them as sparklines. The samples live in memory only (at most 60, cleared by a restart; no database, no `docker.sock`). One is added when the telemetry is read and the host snapshot has changed, so nothing is sampled while neither the dashboard nor a monitor is asking. It shares the 10-second cache of `/api/metrics`. In the repository, not yet in a release.

---

## Mini-SOC Breakdown

The Mini-SOC card lists the alerts of the last hour by `log-sentinel` rule, with a severity filter (All, Critical, High, Medium), **Copy report** and **Export .md**. Only the rule id is read from the shipper's state file: titles are fixed text, so source addresses, user names and log lines never reach the API, the screen or the report. The report follows the selected filter. In the repository, not yet in a release.

---

## Local Development

```bash
# Backend (FastAPI on :8097)
cd backend
pip install -e ".[dev]"
pytest -v
uvicorn homelab_cockpit.app:app --host 127.0.0.1 --port 8097 --reload

# Frontend (Vite + React/TS on :5173 with /api proxy)
cd frontend
npm ci
npm run dev
```

---

## Live Deployment

1. Copy `.env.example` to `.env` (`chmod 600`) and set `COCKPIT_MODE=live` plus a strong `COCKPIT_ACTION_TOKEN`.
2. Install [`collector/cockpit-collector.py`](collector/cockpit-collector.py) under a 30s–60s `systemd` timer writing `/var/lib/homelab-cockpit/snapshot.json`.
3. Start [`docker-compose.example.yml`](docker-compose.example.yml) behind a reverse proxy with an explicit `remote_ip` allowlist.