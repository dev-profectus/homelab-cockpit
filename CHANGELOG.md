# Changelog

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
