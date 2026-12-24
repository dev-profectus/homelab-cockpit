# Security audit, 2026-12-24

Internal red-team review of the API, the host collector, the static hosting and the dashboard, starting from version 1.6.0. It
looked for authentication bypasses, injection, path traversal, race conditions, denial of service and leaks in errors and logs.

**Versions up to and including 1.6.0 are affected by the findings below.** All of them are fixed on `main`, each with a test that
fails without the fix.

| Id | Severity | Finding | Fix |
| :- | :------: | :------ | :-- |
| C1 | P2 | A burst of requests froze the panel and its healthcheck | Concurrent requests share one live reading |
| C2 | P3 | An absurd number from a service made most routes answer 500 | Those numbers are checked like the snapshot's |
| C3 | P3 | The example token was accepted in live mode | It counts as not configured |

## Findings

### C1 · P2 · A burst of requests froze the panel and its healthcheck
- **Where:** `backend/src/homelab_cockpit/app.py`.
- **Effect:** each live overview asks AdGuard Home, the SIEM and the GPU worker, and waits up to 6 s when they do not answer, which is
  normal with the GPU asleep. Every request did this again and held one of the server's worker threads meanwhile. With 200 requests at
  once the healthcheck, which gives up after 3 s, took almost 20 s.
- **Fix:** requests that arrive during a reading get that same reading, and it runs in a thread of its own. The same holds for the
  GPU status. The healthcheck no longer waits for a worker thread. A request on its own still gets a fresh reading.

### C2 · P3 · An absurd number from a service made most routes answer 500
- **Where:** `backend/src/homelab_cockpit/collectors.py`.
- **Effect:** an integer too large for a floating-point number, sent by AdGuard Home or the GPU worker or present in the alert state,
  took the overview, the metrics and the summary down instead of that one value.
- **Fix:** those values go through the same checks as the ones in the snapshot.

### C3 · P3 · The example token was accepted in live mode
- **Where:** `.env.example`, `backend/src/homelab_cockpit/app.py`.
- **Effect:** whoever copied the example file without changing the token could have the GPU worker woken by anyone who knows this
  repository.
- **Fix:** that exact value counts as not configured, so the wake request gets 503.

## Checked, without findings

- The wake token: compared in constant time, refused when missing, and its throttle and cooldown hold under parallel requests.
- Path traversal in the static hosting, script injection in the dashboard and Markdown injection in `/api/summary.md`.

## Known limits

- Reading the panel needs no login, and there is no `Host` filter by default because it would break access through a reverse proxy.
  Keep the panel on a private network or behind a proxy with authentication, as the README says.
