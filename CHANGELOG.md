# Changelog

## [Unreleased]
### Fixed
- A keyboard shortcut pressed as the dashboard appeared could be ignored.
- The Compose template mounts the folders of the snapshot and of the SIEM state, not the two files, so the dashboard no longer keeps showing the first values it read.

## [1.8.0] - 2026-12-28
### Added
- `GET /api/history`: recent CPU, RAM, fullest-disk and DNS-block readings, kept in memory only (at most 60 samples).
- A sparkline of the fullest disk next to the existing CPU and RAM ones.
- The Mini-SOC card lists the active alerts by rule, with a severity filter and a sanitized Markdown report to copy or download. `soc.alerts` carries rule id, severity, fixed title, count and time of the last notification, never addresses or users.
### Changed
- CI scans the Compose template with `compose-guard` 1.9.0 (37 rules).
- The Compose example no longer sets `network_mode: bridge`; it runs on a network of the project. If the host firewall only lets `docker0` reach AdGuard or the SIEM, allow that network too.

## [1.7.1] - 2026-12-27
### Security
- A huge name in the snapshot no longer stalls the alerts and the briefing for seconds, and a long list of containers is cut at 20 names.

### Fixed
- A damaged snapshot could show memory or disk use as `inf%` or as a number with hundreds of digits; both now stay within 0 to 100%.
- A Mini-SOC cooldown with an infinite or far-future time counted as an active alert for ever.

## [1.7.0] - 2026-12-26
### Added
- `GET /api/alerts`: the active alerts as JSON, critical first.
- A critical alert for HIGH/CRITICAL Mini-SOC alerts, in the dashboard, the Markdown briefing and the health copy, and the number of active alerts above the banner.
### Changed
- CI scans the Compose template with `compose-guard` 1.7.0 (35 rules).

## [1.6.1] - 2026-12-24
### Security
Findings of an internal red-team review; details in [`SECURITY_AUDIT.md`](SECURITY_AUDIT.md). Versions up to 1.6.0 are affected.
- **A burst of requests froze the panel (P2):** every overview probed the services again and held a worker thread for up to 6 s. Requests that arrive during a reading now share it, and `/api/health` always answers at once.
- **The example token was accepted in live mode (P3):** the `COCKPIT_ACTION_TOKEN` of `.env.example` now counts as not configured (503). If you copied it, generate your own.
### Fixed
- **A number too large from AdGuard Home, the GPU worker or the alert state** made `/api/overview`, `/api/metrics` and `/api/summary.md` fail with 500; only that value is dropped now.

## [1.6.0] - 2026-12-24
### Changed
- CI scans the Compose template with `compose-guard` 1.6.0 (33 rules).
### Security
- **The token throttle could be outrun:** guesses sent in parallel were all checked before any was counted; more than five a minute got through.
### Fixed
- **UI:** when the API stopped answering after the first load, the dashboard kept showing old figures with no warning; it now says the refresh failed.
- **A Wake-on-LAN packet that failed to send** still started the 10 s cooldown, so the retry got 429.
- **Without a readable snapshot** every refresh added a 0% sample to the CPU and RAM history; no sample is added now.
- **A mistyped port or bracket in `ADGUARD_URL`, `SIEM_URL` or `GPU_OLLAMA_URL`** made the whole dashboard fail with 500; that service now reads as unreachable.
- **A disk with `NaN`/`Infinity` sizes** reached the API as `null` (and `nan% of inf GB` in the summary); they now read as 0 and the disk, with its SMART verdict, stays listed.
- **A backup date at the edge of the calendar** made `/api/summary.md` fail with 500; it is now reported as unreadable.

## [1.5.0] - 2026-12-18
### Added
- **`GET /api/summary.md`:** read-only operational briefing in Markdown (state, CPU/RAM/temperatures, disks, containers, Restic, AdGuard Home and alerts), sent with `Cache-Control: no-store` and without hostnames, addresses or secrets.
### Security
- Every response carries `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` and `Referrer-Policy: no-referrer`; every `/api/` response, errors included, also `Cache-Control: no-store`. The SPA may still be cached.
- CI: all GitHub Actions are pinned to full commit SHAs (with the version as a comment).
- CI scans the Compose template with `compose-guard` 1.5.0 (was 1.0.0) and requires 100/100; the template now sets `cpus`, `pids_limit`, log rotation and `tmpfs` `noexec,nosuid`.
### Fixed
- **`NaN`/`Infinity` in the snapshot** reached `/api/summary.md` ("RAM: inf / 8.0 GB", a "Memory usage at inf%" alert) and the metrics; `1e400` made `/api/overview` fail with 500. Non-finite, overflowing and boolean numbers now fall back to their defaults, and an unreadable CPU temperature is unknown instead of 0 °C.
- **A deeply nested snapshot or SOC state** made `/api/overview` fail with 500; snapshots, SOC state and upstream replies over 4 MiB, not UTF-8 or nested too deeply now read as missing, and files are never read whole.
- **A snapshot dated in the future** (more than 120 s ahead) was never flagged stale; it now is.
- **`X-Action-Token` with non-ASCII bytes** made `/api/gpu/wake` fail with 500 instead of 401.
- **UI:** a hung API kept the dashboard on "loading" (with auto-refresh off) and the Wake button disabled forever; requests now time out after 15 s with an error. An unexpected 200 reply (`null`, a proxy page) shows an error instead of a blank page.
- A missing or unreadable host snapshot was reported as `telemetry snapshot is 0s old`; `/api/summary.md`, Copy MD and the dashboard banner now say there is no readable snapshot.
### Tests
- Robustness: non-finite and overflowing numbers, deeply nested, non-UTF-8, binary and oversized snapshots (read in bounded chunks), future timestamps, upstream replies, token encodings, security headers, and Vitest cases for request timeouts and unexpected replies (135 backend and 135 frontend tests).
- 23 backend cases for `/api/summary.md`: stale, missing, empty or invalid snapshots, naive timestamps, empty or malformed container lists, missing `host`/`storage`/`backup`, out-of-range values, unknown SMART/backup status and the 26 h backup limit (89 backend tests in total).
- 14 Vitest cases for **Copy MD** (clipboard API, plain-HTTP fallback, failures, 2.5 s reset, stale and degraded snapshots) and degraded rendering (stale banner, error screen and Retry, failed refresh keeping the last snapshot, unreachable AdGuard/SOC, empty container list); 118 frontend tests in total.
### Docs
- README: sample `/api/summary.md` output, its behaviour with degraded input, and the Copy MD fallback.

## [1.4.0] - 2026-12-14
### Added
- **Shortcuts help:** a dialog listing the keyboard shortcuts, opened with `?` or from the header and closed with `Esc` or a click outside.
- **Container sorting:** name A–Z, problems first or longest uptime, compatible with the search and status pills.
- **Copy MD:** sanitized Markdown health summary (CPU, RAM, disks, Restic, container counts and alerts), with a copy fallback for plain-HTTP dashboards.
- **Compact view** toggle, persisted in `localStorage`.
- **Tests:** 22 new Vitest cases (plus 4 for the shortcuts help, 98 frontend tests in total).
### Changed
- The container table is now sorted by name by default instead of keeping the server order.
- Version bumped to 1.4.0 (backend, frontend, `/api/health` and the image tag in the examples).

## [1.3.0] - 2026-12-13
### Added
- **Health alerts banner** (`AlertsBanner.tsx`), shown only when there is a real problem: SMART failure, disk > 85% (critical > 95%), memory > 90% (critical > 97%), a failed Restic run, a backup older than 26 h (critical > 48 h), `unhealthy` containers (critical) and `exited`/`dead` containers (warning).
- **Auto-refresh selector** (`15s` / `30s` / `60s` / `Paused`) persisted in `localStorage`; it replaces the ON/OFF button. The default polling interval changes from 10 s to 15 s.
- **Tests:** 21 new Vitest cases and 1 collector test (72 frontend tests in total).
### Fixed
- The collector reports the backup time as ISO-8601 UTC instead of systemd's local format, which browsers cannot parse. Redeploy `collector/cockpit-collector.py` on the host.
- The dashboard no longer crashes when the browser blocks `sessionStorage`.
### Changed
- Version bumped to 1.3.0 (`backend/pyproject.toml`, `__version__` / `GET /api/health`, `frontend/package.json`, README and `docker-compose.example.yml` image `ghcr.io/dev-profectus/homelab-cockpit:1.3.0`).

## [1.2.0] - 2026-12-12
### Added
- **Container search & status pills:** instant, case-insensitive search by container name or image, plus `All` / `Running` / `Unhealthy / Stopped` pills with live counts for the current search, an empty-state row and a red badge for `unhealthy` healthchecks. Filtering lives in a pure `containerFilter.ts` module.
- **Keyboard shortcuts:** `R` refreshes telemetry, `/` focuses (and selects) the container search, `E` exports the JSON snapshot. Ignored inside inputs, textareas, selects and contenteditable elements and when combined with `Ctrl`/`Cmd`/`Alt`; discreet `<kbd>` hints and `aria-keyshortcuts` on the controls (hidden on small screens).
- **Tests:** 49 new Vitest cases for container filtering, the shortcut hook and dashboard integration (51 frontend tests in total).
### Changed
- Version bumped to 1.2.0 (`backend/pyproject.toml`, `__version__` / `GET /api/health`, `frontend/package.json`, README and `docker-compose.example.yml` image `ghcr.io/dev-profectus/homelab-cockpit:1.2.0`).

## [1.1.1] - 2026-12-07
- **Fixed:** a snapshot file containing invalid UTF-8 (e.g. a corrupted or partially written disk block) is now treated as empty instead of raising `UnicodeDecodeError`, so the live API keeps answering instead of returning HTTP 500.
- **Tests:** added 38 edge-case tests for partial/corrupt snapshots, non-list sections, value clamping, unsafe telemetry URLs and the Wake-on-LAN packet layout.

## v1.1.0 (2026-12-04)
- **Security:** `COCKPIT_MODE` now fails closed (`ValueError`) on invalid values instead of silently falling back to `demo`; added brute-force throttling (`429`) and 10s WoL broadcast cooldown on `POST /api/gpu/wake`; sanitized 500 WoL errors; validated `BACKUP_UNIT` and `/dev/*` paths in host collector; verified CI Gitleaks SHA-256 and immutable GHCR semver tags.
- **Fixed:** Made `build_live_overview`, `read_adguard_stats`, and `read_soc_status` resilient to partial/malformed telemetry payloads (zero HTTP 500s); fixed false `degraded` backup status in `cockpit-collector.py` right after reboot and switched to `NamedTemporaryFile` atomic writes; prevented `/api/containers`, `/api/storage`, and `/api/backup` from probing external HTTP targets in `live` mode; added `threading.Lock` for live ring buffer and 10s `/api/metrics` cache.
- **Frontend:** Added React `ErrorBoundary`, `AbortController` polling guard, safe `.json().catch()` on WoL responses, and dynamic GPU button label.
- **Added:** Unit test suite for `collector/cockpit-collector.py` (`test_collector.py`), `GET /api/storage` and `GET /api/backup` endpoints.

## v1.0.0 (2026-12-01)
- Added 60-sample in-memory telemetry ring buffer (`history`) with zero disk writes (`read_only: true` compatible).
- Added pure-SVG live `<Sparkline />` trend charts on CPU, Memory, and AdGuard DNS cards.
- Added automated **Vitest + React Testing Library** frontend suite integrated into GitHub Actions CI.

## v0.2.1 (2026-12-01)
- Added stale host collector detection (`snapshot_stale > 120s`), UI warning banner, and `homelab_snapshot_stale` Prometheus gauge.

## v0.2.0 (2026-11-30)
- Added Prometheus-compatible `GET /api/metrics` endpoint, one-click `Export JSON` snapshot button, `MIT LICENSE`, and `SECURITY.md`.

## v0.1.0 (2026-11-30)
- Initial release: zero-docker-socket FastAPI + React 19/TypeScript/Tailwind cockpit, read-only host collector, fail-closed GPU Wake-on-LAN, interactive demo mode, and non-root GHCR container.
