# Security Policy

## Supported Versions

| Version | Supported |
| :--- | :--- |
| `1.1.x` | Yes |
| `1.0.x` | Yes |
| `< 1.0.0` | No |

## Security Model & Reporting

- **Zero Docker Socket:** The web container never mounts `/var/run/docker.sock`; host state is collected by a separate read-only snapshot writer.
- **Fail-Closed Actions:** In `live` mode, `POST /api/gpu/wake` refuses requests unless `COCKPIT_ACTION_TOKEN` is configured and verified via constant-time `hmac.compare_digest` with brute-force throttling and broadcast cooldown.
- **Audits:** [`SECURITY_AUDIT.md`](SECURITY_AUDIT.md) lists the findings of the latest internal review and the known limits.
- Please report vulnerabilities privately via **GitHub Security Advisories**.
