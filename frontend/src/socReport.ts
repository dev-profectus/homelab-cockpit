import { sanitize } from "./healthMarkdown";
import type { OverviewResponse, SocAlert } from "./types";

export const SOC_FILTERS = [
  { key: "all", label: "All" },
  { key: "CRITICAL", label: "Critical" },
  { key: "HIGH", label: "High" },
  { key: "MEDIUM", label: "Medium" },
] as const;

export type SocFilter = (typeof SOC_FILTERS)[number]["key"];

export function filterSocAlerts(alerts: readonly SocAlert[], filter: SocFilter): SocAlert[] {
  return filter === "all" ? [...alerts] : alerts.filter((a) => a.severity === filter);
}

export const socCount = (alerts: readonly SocAlert[]) =>
  alerts.reduce((total, a) => total + a.count, 0);

const SEVERITIES = ["CRITICAL", "HIGH", "MEDIUM", "UNKNOWN"];

const reportLine = (alert: SocAlert) => {
  const severity = SEVERITIES.includes(alert.severity) ? alert.severity : "UNKNOWN";
  const rule = /^(LS\d{3}|SHIPPER|OTHER)$/.test(alert.rule_id) ? alert.rule_id : "OTHER";
  const notified = Date.parse(alert.notified_at);
  return (
    `- ${severity} ${rule}: ${sanitize(alert.title)} (${Number(alert.count) || 0}x, last notified ` +
    `${Number.isNaN(notified) ? "unknown" : new Date(notified).toISOString()})`
  );
};

/** Mini-SOC alerts of one severity in Markdown: rule ids and fixed titles, no log content. */
export function formatSocReport(
  snapshot: OverviewResponse,
  filter: SocFilter,
  now: number = Date.now()
): string {
  const { soc } = snapshot;
  const shown = filterSocAlerts(soc.alerts ?? [], filter);
  const scope = filter === "all" ? "all severities" : `${filter} only`;
  return `${[
    "# Mini-SOC report",
    "",
    `Generated ${new Date(now).toISOString()}${snapshot.mode === "demo" ? " (demo data)" : ""}`,
    `Filter: ${scope}`,
    `Service: ${soc.reachable ? "reachable" : "offline"}`,
    `Active alerts in the last hour: ${soc.active_cooldown_alerts} (${socCount(shown)} listed)`,
    "",
    "## Alerts",
    ...(shown.length > 0 ? shown.map(reportLine) : ["- None"]),
  ].join("\n")}\n`;
}
