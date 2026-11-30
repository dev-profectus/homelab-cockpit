# Security Policy

## Supported Versions

| Version | Supported |
| :--- | :--- |
| `0.2.x` | Yes |
| `< 0.2.0` | No |

## Security Model & Reporting

- **Zero Docker Socket:** The web container never mounts `/var/run/docker.sock`; host state is collected by a separate read-only snapshot writer.
- **Fail-Closed Actions:** In `live` mode, `POST /api/gpu/wake` refuses requests unless `COCKPIT_ACTION_TOKEN` is configured and verified via constant-time `hmac.compare_digest`.
- Please report vulnerabilities privately via **GitHub Security Advisories**.