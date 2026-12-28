import { useEffect, useState } from "react";
import { ClipboardCopy, Download } from "lucide-react";
import { copyText } from "../clipboard";
import { filterSocAlerts, formatSocReport, SOC_FILTERS, socCount, type SocFilter } from "../socReport";
import type { OverviewResponse } from "../types";

const SEVERITY_STYLE: Record<string, string> = {
  CRITICAL: "bg-rose-500/15 text-rose-300",
  HIGH: "bg-amber-500/15 text-amber-300",
  MEDIUM: "bg-sky-500/15 text-sky-300",
};

const BUTTON =
  "inline-flex items-center gap-1 rounded-md border border-slate-700 bg-slate-950 px-2 py-1 text-[11px] font-medium text-slate-300 hover:border-slate-600 hover:text-white";

/** Active Mini-SOC alerts by rule, with a severity filter and a sanitized Markdown report. */
export function SocAlerts({ data }: { data: OverviewResponse }) {
  const [filter, setFilter] = useState<SocFilter>("all");
  const [copyState, setCopyState] = useState<"idle" | "copied" | "failed">("idle");
  const alerts = data.soc.alerts ?? [];
  const shown = filterSocAlerts(alerts, filter);

  useEffect(() => {
    if (copyState === "idle") return;
    const id = window.setTimeout(() => setCopyState("idle"), 2500);
    return () => window.clearTimeout(id);
  }, [copyState]);

  const handleCopy = async () => {
    setCopyState((await copyText(formatSocReport(data, filter))) ? "copied" : "failed");
  };

  const handleExport = () => {
    const blob = new Blob([formatSocReport(data, filter)], { type: "text/markdown" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `mini-soc-report-${filter.toLowerCase()}.md`;
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="mt-3">
      <div role="group" aria-label="Filter SOC alerts by severity" className="flex flex-wrap gap-1.5">
        {SOC_FILTERS.map(({ key, label }) => (
          <button
            key={key}
            type="button"
            onClick={() => setFilter(key)}
            aria-pressed={filter === key}
            className="inline-flex items-center gap-1 rounded-full border border-slate-700 bg-slate-950 px-2.5 py-0.5 text-[11px] font-medium text-slate-400 hover:text-slate-200 aria-pressed:border-emerald-500 aria-pressed:bg-emerald-600 aria-pressed:text-white"
          >
            {label}
            <span className="font-mono text-[10px]">{socCount(filterSocAlerts(alerts, key))}</span>
          </button>
        ))}
      </div>

      {shown.length > 0 ? (
        <ul aria-label="Mini-SOC alerts" className="mt-2 max-h-40 space-y-1 overflow-y-auto">
          {shown.map((alert) => (
            <li key={alert.rule_id} className="flex items-start gap-2 text-[11px] text-slate-300">
              <span
                className={`shrink-0 rounded px-1.5 font-mono font-semibold ${
                  SEVERITY_STYLE[alert.severity] ?? "bg-slate-800 text-slate-400"
                }`}
              >
                {alert.severity}
              </span>
              <span className="min-w-0 flex-1">
                <span className="font-mono text-slate-500">{alert.rule_id}</span> {alert.title}
              </span>
              <span className="shrink-0 font-mono text-slate-400">{alert.count}×</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-2 text-[11px] text-slate-500">
          {filter === "all" ? "No alerts in the last hour." : "No alerts of this severity."}
        </p>
      )}

      <div className="mt-2 flex gap-1.5">
        <button type="button" onClick={() => void handleCopy()} className={BUTTON} aria-live="polite">
          <ClipboardCopy className="h-3 w-3" />
          {copyState === "copied" ? "Copied" : copyState === "failed" ? "Copy failed" : "Copy report"}
        </button>
        <button type="button" onClick={handleExport} className={BUTTON}>
          <Download className="h-3 w-3" />
          Export .md
        </button>
      </div>
    </div>
  );
}
