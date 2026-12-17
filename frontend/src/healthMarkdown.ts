import { collectAlerts, parseBackupTimestamp } from "./components/AlertsBanner";
import { hasIssue } from "./containerFilter";
import type { OverviewResponse } from "./types";

// Applied to every free-text value that reaches the summary, which is meant to be pasted elsewhere.
const REDACTIONS: readonly [RegExp, string][] = [
  [/\b[a-z][a-z0-9+.-]*:\/\/\S+/gi, "[url]"],
  [/\S+@\S+/g, "[redacted]"],
  [/\b(?:\d{1,3}\.){3}\d{1,3}(?:\/\d{1,2})?(?::\d+)?(?::\S*)?/g, "[ip]"],
  [/(?<![\w:])(?:[0-9a-f]{0,4}:){2,7}[0-9a-f]{0,4}(?![\w:])/gi, "[ip]"],
  [/\b(?:[a-z0-9-]+\.)+[a-z]{2,}(?::\S*)?/gi, "[host]"],
  [/[A-Za-z0-9+=_-]{32,}/g, "[redacted]"],
];

/** Removes addresses and token-like strings, then neutralizes Markdown and line breaks. */
export function sanitize(value: string): string {
  const redacted = REDACTIONS.reduce(
    (text, [pattern, replacement]) => text.replace(pattern, replacement),
    value.replace(/\s+/g, " ").trim()
  );
  return redacted.replace(/[\\`*_<>|#~]|\[(?!url\]|ip\]|host\]|redacted\])/g, "\\$&");
}

const knownValue = (value: string, known: readonly string[]) =>
  known.find((k) => k.toLowerCase() === value.toLowerCase()) ?? "unknown";

const isoTime = (value: string | null) => {
  const parsed = value ? parseBackupTimestamp(value) : null;
  return parsed === null ? "none recorded" : new Date(parsed).toISOString();
};

/**
 * Stale means older than 120 s, so a stale snapshot aged 0 s was missing or unreadable
 * on the server rather than fresh.
 */
export function staleText(snapshot: OverviewResponse): string {
  return snapshot.snapshot_age_seconds > 0
    ? `telemetry snapshot is ${snapshot.snapshot_age_seconds}s old`
    : "no readable telemetry snapshot";
}

/** Health summary of a snapshot in Markdown, without hostnames, URLs, addresses or tokens. */
export function formatHealthMarkdown(snapshot: OverviewResponse, now: number = Date.now()): string {
  const { host, storage, backup, containers } = snapshot;
  const alerts = collectAlerts(snapshot, now);
  const ramPercent = host.ram_total_gb > 0 ? (host.ram_used_gb / host.ram_total_gb) * 100 : 0;
  const unhealthy = containers.filter((c) => c.health.toLowerCase() === "unhealthy").length;
  const running = containers.filter((c) => c.state.toLowerCase() === "running").length;

  const verdict =
    alerts.length > 0
      ? `${alerts.length} alert(s)`
      : snapshot.snapshot_stale
        ? "stale telemetry"
        : "healthy";

  const lines = [
    `# Homelab health: ${verdict}`,
    "",
    `Generated ${new Date(now).toISOString()}${snapshot.mode === "demo" ? " (demo data)" : ""}`,
    ...(snapshot.snapshot_stale ? [`Warning: ${staleText(snapshot)}.`] : []),
    "",
    "## Host",
    `- CPU: ${host.cpu_percent.toFixed(1)}%` +
      (host.cpu_temp_c === null ? "" : ` (${host.cpu_temp_c} °C)`),
    `- RAM: ${host.ram_used_gb.toFixed(1)} / ${host.ram_total_gb.toFixed(1)} GB (${ramPercent.toFixed(0)}%)`,
    "",
    "## Disks",
    ...storage.map(
      (d) =>
        `- ${sanitize(d.mount)}: ${d.used_percent.toFixed(1)}% of ${d.total_gb.toFixed(0)} GB, ` +
        `SMART ${knownValue(d.smart_status, ["PASSED", "FAILED"])}`
    ),
    "",
    "## Restic backup",
    `- Status: ${knownValue(backup.status, ["healthy", "degraded"])}`,
    `- Last snapshot: ${isoTime(backup.last_snapshot_at)}`,
    "",
    "## Containers",
    `- ${containers.length} total, ${running} running, ${unhealthy} unhealthy, ` +
      `${containers.filter(hasIssue).length} needing attention`,
  ];

  if (alerts.length > 0) {
    lines.push("", "## Alerts");
    lines.push(...alerts.map((a) => `- ${a.severity.toUpperCase()}: ${sanitize(a.message)}`));
  }
  return `${lines.join("\n")}\n`;
}
