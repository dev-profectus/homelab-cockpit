"""Severity and title of each log-sentinel rule, for the Mini-SOC breakdown.

The shipper's state file records an alert as ``rule_id|source address|resource``. Only the rule id
is read from it: the titles below are fixed text, so no address or user name reaches the API.
"""

from __future__ import annotations

SOC_RULES: dict[str, tuple[str, str]] = {
    "LS001": ("HIGH", "SSH brute-force attempt detected"),
    "LS002": ("CRITICAL", "Possible SSH compromise after repeated failures"),
    "LS003": ("MEDIUM", "Host firewall port scan detected"),
    "LS004": ("MEDIUM", "Reverse-proxy HTTP probing or auth error burst"),
    "LS005": ("HIGH", "Excessive blocked DNS queries from client"),
    "LS006": ("HIGH", "Repeated sudo privilege escalation failures"),
    "LS007": ("HIGH", "Sensitive path probing on reverse proxy"),
    "LS008": ("HIGH", "Possible DNS tunneling or exfiltration"),
    "LS009": ("HIGH", "Exploit payload in web request"),
    "LS010": ("MEDIUM", "Upstream HTTP 5xx error burst"),
    "LS011": ("HIGH", "SSH password spraying or user enumeration"),
    "LS012": ("MEDIUM", "Web path enumeration (directory brute-forcing)"),
    "LS013": ("CRITICAL", "Secret or source file served to a web client"),
    "LS014": ("HIGH", "Direct root login over SSH"),
    "LS015": ("HIGH", "Server-side request forgery against cloud metadata"),
    "LS016": ("HIGH", "HTTP authentication brute force or credential stuffing"),
    "SHIPPER": ("HIGH", "Log shipper could not analyse part of the logs"),
}
OTHER_RULE = ("OTHER", "UNKNOWN", "Rule not known to this cockpit version")

SEVERITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "UNKNOWN": 3}
