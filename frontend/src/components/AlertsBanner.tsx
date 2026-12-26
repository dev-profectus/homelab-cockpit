import { AlertOctagon, AlertTriangle } from "lucide-react";
import type { OverviewResponse } from "../types";

export type AlertSeverity = "critical" | "warning";

export interface SystemAlert {
  id: string;
  severity: AlertSeverity;
  message: string;
}

export const DISK_USAGE_LIMIT = 85;
export const DISK_USAGE_CRITICAL = 95;
export const RAM_USAGE_LIMIT = 90;
export const RAM_USAGE_CRITICAL = 97;
export const BACKUP_MAX_AGE_HOURS = 26;
export const BACKUP_CRITICAL_AGE_HOURS = 48;

/**
 * Epoch milliseconds of a backup timestamp, or null when it cannot be read. Older collectors
 * send the systemd form ("Sun 2026-12-13 03:00:12 WET"); zone names other than UTC are read
 * as local time, which is off by hours at most against a threshold of more than a day.
 */
export function parseBackupTimestamp(value: string): number | null {
  const systemd = /(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2})( UTC)?/.exec(value);
  const iso = systemd ? `${systemd[1]}T${systemd[2]}${systemd[3] ? "Z" : ""}` : value;
  const parsed = Date.parse(iso);
  return Number.isNaN(parsed) ? null : parsed;
}

/** Every real problem in the snapshot, critical ones first. Healthy systems yield []. */
export function collectAlerts(data: OverviewResponse, now: number = Date.now()): SystemAlert[] {
  const alerts: SystemAlert[] = [];
  const add = (id: string, severity: AlertSeverity, message: string) =>
    alerts.push({ id, severity, message });

  for (const disk of data.storage) {
    // "UNKNOWN" means SMART could not be queried, which is not a failure.
    if (disk.smart_status.toUpperCase() === "FAILED") {
      add(`smart-${disk.device}`, "critical", `SMART failure on ${disk.device} (${disk.mount})`);
    }
    if (disk.used_percent > DISK_USAGE_LIMIT) {
      add(
        `disk-${disk.mount}`,
        disk.used_percent > DISK_USAGE_CRITICAL ? "critical" : "warning",
        `Disk ${disk.mount} is ${disk.used_percent.toFixed(1)}% full`
      );
    }
  }

  const { ram_used_gb, ram_total_gb } = data.host;
  const ram = ram_total_gb > 0 ? (ram_used_gb / ram_total_gb) * 100 : 0;
  if (ram > RAM_USAGE_LIMIT) {
    add(
      "ram",
      ram > RAM_USAGE_CRITICAL ? "critical" : "warning",
      `Memory usage at ${ram.toFixed(0)}%`
    );
  }

  const { status, last_snapshot_at } = data.backup;
  if (status === "degraded") {
    add("backup-failed", "critical", "The last Restic backup run failed");
  }
  if (last_snapshot_at) {
    const taken = parseBackupTimestamp(last_snapshot_at);
    if (taken === null) {
      add("backup-unreadable", "warning", "Restic backup timestamp is unreadable");
    } else {
      const hours = (now - taken) / 3_600_000;
      if (hours > BACKUP_MAX_AGE_HOURS) {
        add(
          "backup-late",
          hours > BACKUP_CRITICAL_AGE_HOURS ? "critical" : "warning",
          `Restic backup is overdue (last run ${Math.floor(hours)}h ago)`
        );
      }
    }
  }

  const unhealthy = data.containers.filter((c) => c.health.toLowerCase() === "unhealthy");
  if (unhealthy.length > 0) {
    add(
      "containers-unhealthy",
      "critical",
      `Unhealthy containers: ${unhealthy.map((c) => c.name).join(", ")}`
    );
  }
  const stopped = data.containers.filter((c) => ["exited", "dead"].includes(c.state.toLowerCase()));
  if (stopped.length > 0) {
    add(
      "containers-stopped",
      "warning",
      `Stopped containers: ${stopped.map((c) => c.name).join(", ")}`
    );
  }

  const soc = data.soc?.active_cooldown_alerts ?? 0;
  if (soc > 0) {
    add("soc", "critical", `Mini-SOC has ${soc} active HIGH/CRITICAL alert(s)`);
  }

  return alerts.sort((a, b) => Number(b.severity === "critical") - Number(a.severity === "critical"));
}

export function AlertsBanner({ data, now }: { data: OverviewResponse; now?: number }) {
  const alerts = collectAlerts(data, now);
  if (alerts.length === 0) return null;

  const critical = alerts.some((a) => a.severity === "critical");
  return (
    <section
      aria-label="System health alerts"
      aria-live="polite"
      className={`mt-5 rounded-xl border px-4 py-3 ${
        critical ? "border-rose-500/40 bg-rose-500/10" : "border-amber-500/40 bg-amber-500/10"
      }`}
    >
      <p className="mb-2 text-xs font-semibold text-slate-200">
        {alerts.length === 1 ? "1 active alert" : `${alerts.length} active alerts`}
      </p>
      <ul className="space-y-1.5">
        {alerts.map((alert) => {
          const isCritical = alert.severity === "critical";
          const Icon = isCritical ? AlertOctagon : AlertTriangle;
          return (
            <li
              key={alert.id}
              data-severity={alert.severity}
              className={`flex items-start gap-2 text-xs ${
                isCritical ? "text-rose-200" : "text-amber-200"
              }`}
            >
              <Icon
                aria-hidden="true"
                className={`mt-0.5 h-4 w-4 shrink-0 ${
                  isCritical ? "text-rose-400" : "text-amber-400"
                }`}
              />
              <span className="font-semibold uppercase tracking-wide">{alert.severity}</span>
              <span>{alert.message}</span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
