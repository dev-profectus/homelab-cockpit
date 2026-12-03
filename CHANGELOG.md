# Changelog

## Unreleased
- Added GET /api/storage and GET /api/backup focused telemetry endpoints.
- Added 	hreading.Lock for live ring buffer and 10s overview cache for /api/metrics.
- **Security:** Validated /dev/* paths before smartctl, added subprocess timeout handling, verified CI Gitleaks SHA-256, and made GHCR semver tags immutable.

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
