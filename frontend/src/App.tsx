import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  BatteryCharging,
  Box,
  ClipboardCopy,
  Cpu,
  Database,
  Download,
  HardDrive,
  KeyRound,
  MemoryStick,
  Power,
  RefreshCw,
  Search,
  Server,
  Shield,
  ShieldAlert,
  ShieldCheck,
  Thermometer,
  Zap,
} from "lucide-react";
import { isOverviewResponse, requestJson, RequestTimeoutError } from "./apiFetch";
import { copyText } from "./clipboard";
import { AlertsBanner } from "./components/AlertsBanner";
import { ShortcutsHelp } from "./components/ShortcutsHelp";
import { SocAlerts } from "./components/SocAlerts";
import { Sparkline } from "./components/Sparkline";
import {
  CONTAINER_FILTERS,
  countByFilter,
  filterContainers,
  type ContainerFilter,
} from "./containerFilter";
import { CONTAINER_SORTS, sortContainers, type ContainerSort } from "./containerSort";
import { useDensity } from "./density";
import { formatHealthMarkdown } from "./healthMarkdown";
import { REFRESH_OPTIONS, useRefreshInterval } from "./refreshInterval";
import { SHORTCUT_KEYS, useKeyboardShortcuts } from "./useKeyboardShortcuts";
import type { OverviewResponse, WakeResponse } from "./types";

function formatTimestamp(iso: string | null): string {
  if (!iso) return "No snapshot recorded";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  return dt.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function Kbd({ children }: { children: string }) {
  return (
    <kbd className="hidden rounded border border-slate-700 bg-slate-950 px-1 font-mono text-[10px] leading-4 text-slate-500 sm:inline-block">
      {children}
    </kbd>
  );
}

function ProgressBar({
  percent,
  colorClass,
}: {
  percent: number;
  colorClass: string;
}) {
  const clamped = Math.max(0, Math.min(100, percent));
  return (
    <div className="h-2 w-full overflow-hidden rounded-full bg-slate-800">
      <div
        className={`h-full rounded-full transition-all duration-500 ${colorClass}`}
        style={{ width: `${clamped}%` }}
      />
    </div>
  );
}

export default function App() {
  const [data, setData] = useState<OverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const refresh = useRefreshInterval();
  const { density, toggle: toggleDensity } = useDensity();
  const [helpOpen, setHelpOpen] = useState(false);
  const [copyState, setCopyState] = useState<"idle" | "copied" | "failed">("idle");
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<ContainerFilter>("all");
  const [sort, setSort] = useState<ContainerSort>("name");
  const [actionToken, setActionToken] = useState<string>(() => {
    try {
      return sessionStorage.getItem("cockpit_action_token") ?? "";
    } catch {
      return ""; // Storage blocked by the browser: the token is typed again.
    }
  });
  const [waking, setWaking] = useState(false);
  const [wakeBanner, setWakeBanner] = useState<{
    ok: boolean;
    text: string;
  } | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const searchRef = useRef<HTMLInputElement | null>(null);

  const fetchOverview = useCallback(async () => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const res = await requestJson("/api/overview", { signal: controller.signal });
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
      if (!isOverviewResponse(res.body)) {
        throw new Error("Unexpected response from /api/overview");
      }
      setData(res.body);
      setError(null);
    } catch (err) {
      // Superseded by a newer refresh: that one reports its own result.
      if (controller.signal.aborted && !(err instanceof RequestTimeoutError)) return;
      setError(err instanceof Error ? err.message : "Failed to fetch telemetry");
    } finally {
      if (abortRef.current === controller) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void fetchOverview();
  }, [fetchOverview]);

  useEffect(() => {
    if (refresh.intervalMs === null) return;
    const id = window.setInterval(() => {
      void fetchOverview();
    }, refresh.intervalMs);
    return () => window.clearInterval(id);
  }, [refresh.intervalMs, fetchOverview]);

  const handleExportJson = () => {
    if (!data) return;
    const blob = new Blob([JSON.stringify(data, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `homelab-cockpit-${data.mode}-snapshot.json`;
    link.click();
    URL.revokeObjectURL(url);
  };

  useEffect(() => {
    if (copyState === "idle") return;
    const id = window.setTimeout(() => setCopyState("idle"), 2500);
    return () => window.clearTimeout(id);
  }, [copyState]);

  const handleCopyMarkdown = async () => {
    if (!data) return;
    setCopyState((await copyText(formatHealthMarkdown(data))) ? "copied" : "failed");
  };

  const handleTokenChange = (val: string) => {
    setActionToken(val);
    try {
      if (val) {
        sessionStorage.setItem("cockpit_action_token", val);
      } else {
        sessionStorage.removeItem("cockpit_action_token");
      }
    } catch {
      // Storage blocked: the token lives only in component state.
    }
  };

  const handleWakeGpu = async () => {
    setWaking(true);
    setWakeBanner(null);
    try {
      const headers: Record<string, string> = {};
      if (actionToken.trim()) {
        headers["X-Action-Token"] = actionToken.trim();
      }
      const res = await requestJson("/api/gpu/wake", { method: "POST", headers });
      const body = (
        typeof res.body === "object" && res.body !== null ? res.body : {}
      ) as Partial<WakeResponse> & { detail?: string };
      if (!res.ok) {
        setWakeBanner({
          ok: false,
          text: body.detail ?? `Wake failed (HTTP ${res.status})`,
        });
        return;
      }
      setWakeBanner({
        ok: true,
        text: body.message ?? "Wake-on-LAN packet sent.",
      });
      await fetchOverview();
    } catch (err) {
      setWakeBanner({
        ok: false,
        text: err instanceof Error ? err.message : "Network error",
      });
    } finally {
      setWaking(false);
    }
  };

  const filteredContainers = useMemo(
    () => (data ? sortContainers(filterContainers(data.containers, query, filter), sort) : []),
    [data, query, filter, sort]
  );

  const filterCounts = useMemo(
    () => countByFilter(data?.containers ?? [], query),
    [data, query]
  );

  // While the help dialog is open, the page behind it does not react to shortcuts.
  useKeyboardShortcuts({
    refresh: () => {
      if (!helpOpen) void fetchOverview();
    },
    search: () => {
      if (helpOpen) return;
      searchRef.current?.focus();
      searchRef.current?.select();
    },
    export: () => {
      if (!helpOpen) handleExportJson();
    },
    help: () => setHelpOpen((open) => !open),
  });

  const runningCount = useMemo(
    () => (data ? data.containers.filter((c) => c.state === "running").length : 0),
    [data]
  );

  if (loading && !data) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-950 text-slate-300">
        <div className="flex items-center gap-3 text-sm">
          <RefreshCw className="h-5 w-5 animate-spin text-emerald-400" />
          Loading Homelab Cockpit telemetry...
        </div>
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-950 p-6">
        <div className="max-w-md rounded-2xl border border-rose-500/40 bg-slate-900 p-6 text-center">
          <ShieldAlert className="mx-auto mb-3 h-8 w-8 text-rose-400" />
          <h1 className="text-lg font-semibold text-white">Telemetry Unavailable</h1>
          <p className="mt-1 text-sm text-slate-400">{error}</p>
          <button
            onClick={() => void fetchOverview()}
            className="mt-4 inline-flex items-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-500"
          >
            <RefreshCw className="h-4 w-4" /> Retry
          </button>
        </div>
      </div>
    );
  }

  if (!data) return null;

  const ramPercent = (data.host.ram_used_gb / data.host.ram_total_gb) * 100;
  const gpuOnline = data.gpu.state === "online";
  const diskTrend = data.history.flatMap((h) =>
    typeof h.disk_percent === "number" ? [h.disk_percent] : []
  );

  return (
    <div data-density={density} className="min-h-screen bg-slate-950 text-slate-100">
      <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:px-8">
        {/* Header */}
        <header className="flex flex-col gap-4 border-b border-slate-800/80 pb-5 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-emerald-500/30 bg-emerald-500/10 text-emerald-400">
              <Server className="h-6 w-6" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-xl font-bold tracking-tight text-white">
                  Homelab Cockpit
                </h1>
                <span
                  className={`rounded-full px-2.5 py-0.5 text-xs font-semibold uppercase tracking-wide ${
                    data.mode === "live"
                      ? "border border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
                      : "border border-amber-500/40 bg-amber-500/15 text-amber-300"
                  }`}
                >
                  {data.mode === "live" ? "Live Production" : "Interactive Demo"}
                </span>
                <span className="rounded-md bg-slate-800 px-2 py-0.5 font-mono text-xs text-slate-400">
                  v{data.version}
                </span>
              </div>
              <p className="mt-0.5 text-xs text-slate-400">
                {data.host.hostname} · {data.host.os_name} · Uptime {data.host.uptime_human}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <label
              className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                refresh.intervalMs !== null
                  ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                  : "border-slate-700 bg-slate-900 text-slate-400"
              }`}
            >
              <Activity className="h-3.5 w-3.5" />
              Auto-refresh
              <select
                aria-label="Auto-refresh interval"
                value={refresh.value}
                onChange={(e) => refresh.select(e.target.value)}
                className="cursor-pointer rounded border border-slate-700 bg-slate-950 px-1 text-slate-200 focus:border-emerald-500 focus:outline-none"
              >
                {REFRESH_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
            <button
              onClick={() => void fetchOverview()}
              title={`Refresh telemetry (${SHORTCUT_KEYS.refresh})`}
              aria-keyshortcuts={SHORTCUT_KEYS.refresh}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-slate-600 hover:bg-slate-800"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
              <Kbd>{SHORTCUT_KEYS.refresh}</Kbd>
            </button>
            <button
              onClick={handleExportJson}
              title={`Export JSON snapshot (${SHORTCUT_KEYS.export})`}
              aria-keyshortcuts={SHORTCUT_KEYS.export}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-slate-600 hover:bg-slate-800"
            >
              <Download className="h-3.5 w-3.5" />
              Export JSON
              <Kbd>{SHORTCUT_KEYS.export}</Kbd>
            </button>
            <button
              onClick={() => void handleCopyMarkdown()}
              title="Copy a sanitized health summary in Markdown"
              aria-live="polite"
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-slate-600 hover:bg-slate-800"
            >
              <ClipboardCopy className="h-3.5 w-3.5" />
              {copyState === "copied" ? "Copied" : copyState === "failed" ? "Copy failed" : "Copy MD"}
            </button>
            <button
              onClick={toggleDensity}
              aria-pressed={density === "compact"}
              className="inline-flex items-center rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-slate-600 hover:bg-slate-800 aria-pressed:border-emerald-500/40 aria-pressed:bg-emerald-500/10 aria-pressed:text-emerald-300"
            >
              Compact
            </button>
            <button
              onClick={() => setHelpOpen(true)}
              aria-label="Keyboard shortcuts"
              aria-haspopup="dialog"
              aria-keyshortcuts={SHORTCUT_KEYS.help}
              title={`Keyboard shortcuts (${SHORTCUT_KEYS.help})`}
              className="inline-flex items-center rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:border-slate-600 hover:bg-slate-800"
            >
              ?
            </button>
          </div>
        </header>

        <AlertsBanner data={data} />

        {error && (
          <div
            role="alert"
            className="mt-5 flex items-center gap-3 rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-xs text-rose-200"
          >
            <ShieldAlert className="h-4 w-4 shrink-0 text-rose-400" />
            <span>Refresh failed ({error}). The figures below are from the last good reply.</span>
          </div>
        )}

        {data.snapshot_stale && (
          <div className="mt-5 flex items-center gap-3 rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-xs text-amber-200">
            <ShieldAlert className="h-4 w-4 shrink-0 text-amber-400" />
            <span>
              {data.snapshot_age_seconds > 0
                ? `Host telemetry snapshot is stale (${data.snapshot_age_seconds}s old).`
                : "No readable host telemetry snapshot."}{" "}
              Verify{" "}
              <code className="font-mono text-amber-100">cockpit-collector.timer</code> on the host.
            </span>
          </div>
        )}

        {/* Top KPI Row */}
        <section className="mt-6 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
            <div className="flex items-center justify-between text-xs text-slate-400">
              <span className="flex items-center gap-1.5 font-medium">
                <Cpu className="h-4 w-4 text-sky-400" /> CPU Load
              </span>
              {data.host.cpu_temp_c !== null && (
                <span className="inline-flex items-center gap-1 rounded-md bg-slate-800 px-2 py-0.5 font-mono text-slate-300">
                  <Thermometer className="h-3 w-3 text-amber-400" />
                  {data.host.cpu_temp_c.toFixed(0)} °C
                </span>
              )}
            </div>
            <p className="mt-2 text-2xl font-bold text-white">
              {data.host.cpu_percent.toFixed(1)}%
            </p>
            <div className="mt-3">
              <ProgressBar
                percent={data.host.cpu_percent}
                colorClass={data.host.cpu_percent > 85 ? "bg-rose-500" : "bg-sky-400"}
              />
            </div>
            <Sparkline
              values={data.history.map((h) => h.cpu_percent)}
              strokeColor="#38bdf8"
              label="CPU usage trend"
            />
          </div>

          <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
            <div className="flex items-center justify-between text-xs text-slate-400">
              <span className="flex items-center gap-1.5 font-medium">
                <MemoryStick className="h-4 w-4 text-violet-400" /> Memory
              </span>
              <span className="font-mono">{ramPercent.toFixed(0)}%</span>
            </div>
            <p className="mt-2 text-2xl font-bold text-white">
              {data.host.ram_used_gb.toFixed(1)}{" "}
              <span className="text-sm font-normal text-slate-400">
                / {data.host.ram_total_gb.toFixed(1)} GB
              </span>
            </p>
            <div className="mt-3">
              <ProgressBar
                percent={ramPercent}
                colorClass={ramPercent > 85 ? "bg-rose-500" : "bg-violet-400"}
              />
            </div>
            <Sparkline
              values={data.history.map((h) => h.ram_percent)}
              strokeColor="#a78bfa"
              label="Memory usage trend"
            />
          </div>

          <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
            <div className="flex items-center justify-between text-xs text-slate-400">
              <span className="flex items-center gap-1.5 font-medium">
                <BatteryCharging className="h-4 w-4 text-emerald-400" /> Built-In UPS
              </span>
              {data.host.battery_limit_percent !== null && (
                <span className="rounded-md bg-emerald-500/10 px-2 py-0.5 font-mono text-emerald-300">
                  Cap {data.host.battery_limit_percent}%
                </span>
              )}
            </div>
            <p className="mt-2 text-2xl font-bold text-white">
              {data.host.battery_percent !== null ? `${data.host.battery_percent}%` : "AC Only"}
            </p>
            <div className="mt-3">
              <ProgressBar
                percent={data.host.battery_percent ?? 100}
                colorClass="bg-emerald-400"
              />
            </div>
          </div>

          <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
            <div className="flex items-center justify-between text-xs text-slate-400">
              <span className="flex items-center gap-1.5 font-medium">
                <Box className="h-4 w-4 text-teal-400" /> Containers
              </span>
              <span className="inline-flex items-center gap-1 text-emerald-400">
                <span className="h-2 w-2 rounded-full bg-emerald-400" /> Zero docker.sock
              </span>
            </div>
            <p className="mt-2 text-2xl font-bold text-white">
              {runningCount}{" "}
              <span className="text-sm font-normal text-slate-400">
                / {data.containers.length} running
              </span>
            </p>
            <p className="mt-3 text-xs text-slate-400">
              Updated {formatTimestamp(data.generated_at)}
            </p>
          </div>
        </section>

        {/* Control & Security Row */}
        <section className="mt-6 grid grid-cols-1 gap-4 lg:grid-cols-3">
          {/* GPU Worker */}
          <div className="flex flex-col justify-between rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
            <div>
              <div className="flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
                  <Zap className="h-4 w-4 text-amber-400" /> {data.gpu.name}
                </h2>
                <span
                  className={`rounded-full px-2.5 py-0.5 text-xs font-semibold uppercase ${
                    gpuOnline
                      ? "bg-emerald-500/15 text-emerald-300"
                      : "bg-slate-800 text-slate-300"
                  }`}
                >
                  {gpuOnline ? "Online" : data.gpu.state}
                </span>
              </div>

              <div className="mt-4 rounded-xl border border-slate-800 bg-slate-950/70 p-3">
                <p className="text-xs font-medium text-slate-400">Loaded VRAM Models</p>
                {data.gpu.loaded_models.length > 0 ? (
                  <ul className="mt-2 space-y-1">
                    {data.gpu.loaded_models.map((m) => (
                      <li key={m} className="font-mono text-xs text-emerald-300">
                        • {m}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="mt-1.5 text-xs text-slate-500">
                    {gpuOnline ? "Online — 0 models currently loaded" : "Asleep (S3) — zero idle draw"}
                  </p>
                )}
              </div>
              <p className="mt-2.5 text-xs text-slate-400">{data.gpu.auto_sleep_policy}</p>
            </div>

            <div className="mt-4 space-y-2.5">
              {data.mode === "live" && (
                <div className="relative">
                  <KeyRound className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
                  <input
                    type="password"
                    value={actionToken}
                    onChange={(e) => handleTokenChange(e.target.value)}
                    placeholder="X-Action-Token (session only)"
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 py-2 pl-9 pr-3 text-xs text-slate-200 placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
                  />
                </div>
              )}

              <button
                onClick={() => void handleWakeGpu()}
                disabled={waking || !data.gpu.wol_configured}
                className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-emerald-500 disabled:cursor-not-allowed disabled:opacity-50"
              >
                <Power className="h-4 w-4" />
                {waking ? "Broadcasting Magic Packet..." : `Wake ${data.gpu.name} (WoL)`}
              </button>

              {wakeBanner && (
                <p
                  className={`rounded-lg px-3 py-2 text-xs ${
                    wakeBanner.ok
                      ? "border border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                      : "border border-rose-500/30 bg-rose-500/10 text-rose-300"
                  }`}
                >
                  {wakeBanner.text}
                </p>
              )}
            </div>
          </div>

          {/* AdGuard Home */}
          <div className="flex flex-col justify-between rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
            <div>
              <div className="flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
                  <Shield className="h-4 w-4 text-emerald-400" /> AdGuard Home DNS
                </h2>
                <span
                  className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                    data.adguard.reachable
                      ? "bg-emerald-500/15 text-emerald-300"
                      : "bg-slate-800 text-slate-400"
                  }`}
                >
                  {data.adguard.reachable ? "Protected" : "Unconfigured"}
                </span>
              </div>

              <div className="mt-4 flex items-baseline gap-2">
                <span className="text-3xl font-bold text-emerald-400">
                  {data.adguard.blocked_percent.toFixed(1)}%
                </span>
                <span className="text-xs text-slate-400">queries blocked</span>
              </div>

              <div className="mt-3">
                <ProgressBar percent={data.adguard.blocked_percent} colorClass="bg-emerald-400" />
                <Sparkline
                  values={data.history.map((h) => h.adguard_blocked_percent)}
                  strokeColor="#34d399"
                  label="AdGuard DNS block trend"
                />
              </div>

              <dl className="mt-5 grid grid-cols-3 gap-2 text-center">
                <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-2.5">
                  <dt className="text-[11px] text-slate-400">Total DNS</dt>
                  <dd className="mt-1 font-mono text-sm font-semibold text-white">
                    {data.adguard.total_queries.toLocaleString()}
                  </dd>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-2.5">
                  <dt className="text-[11px] text-slate-400">Blocked</dt>
                  <dd className="mt-1 font-mono text-sm font-semibold text-rose-300">
                    {data.adguard.blocked_queries.toLocaleString()}
                  </dd>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-2.5">
                  <dt className="text-[11px] text-slate-400">Avg Latency</dt>
                  <dd className="mt-1 font-mono text-sm font-semibold text-sky-300">
                    {data.adguard.avg_processing_ms.toFixed(1)} ms
                  </dd>
                </div>
              </dl>
            </div>
            <p className="mt-4 text-xs text-slate-400">
              Network-wide IPv4 + IPv6 Link-Local DNS · Upstream Quad9 DoH
            </p>
          </div>

          {/* Mini-SOC + Restic Backup */}
          <div className="flex flex-col justify-between gap-4 rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
            <div>
              <div className="flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
                  {data.soc.active_cooldown_alerts > 0 ? (
                    <ShieldAlert className="h-4 w-4 text-rose-400" />
                  ) : (
                    <ShieldCheck className="h-4 w-4 text-emerald-400" />
                  )}
                  Mini-SOC (log-sentinel)
                </h2>
                <span
                  className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                    data.soc.reachable
                      ? "bg-emerald-500/15 text-emerald-300"
                      : "bg-slate-800 text-slate-400"
                  }`}
                >
                  {data.soc.reachable ? `v${data.soc.service_version ?? "active"}` : "Offline"}
                </span>
              </div>
              <div className="mt-3 flex items-center justify-between rounded-xl border border-slate-800 bg-slate-950/70 px-3 py-2.5 text-xs">
                <span className="text-slate-400">Active alerts (1h)</span>
                <span
                  className={`font-mono font-bold ${
                    data.soc.active_cooldown_alerts > 0 ? "text-rose-400" : "text-emerald-400"
                  }`}
                >
                  {data.soc.active_cooldown_alerts}
                </span>
              </div>
              <SocAlerts data={data} />
              <p className="mt-2 truncate font-mono text-[11px] text-slate-500">
                Sources: {data.soc.monitored_sources.join(", ")}
              </p>
            </div>

            <div className="border-t border-slate-800 pt-4">
              <div className="flex items-center justify-between">
                <h3 className="flex items-center gap-2 text-sm font-semibold text-white">
                  <Database className="h-4 w-4 text-sky-400" /> Offsite Backup
                </h3>
                <span
                  className={`rounded-full px-2.5 py-0.5 text-xs font-semibold uppercase ${
                    data.backup.status === "healthy"
                      ? "bg-emerald-500/15 text-emerald-300"
                      : "bg-amber-500/15 text-amber-300"
                  }`}
                >
                  {data.backup.status}
                </span>
              </div>
              <p className="mt-2 text-xs text-slate-300">{data.backup.engine}</p>
              <p className="mt-1 text-xs text-slate-400">
                Last snapshot:{" "}
                <span className="font-mono text-slate-200">
                  {formatTimestamp(data.backup.last_snapshot_at)}
                </span>
              </p>
              <p className="mt-1 text-[11px] text-slate-500">
                Retention: {data.backup.retention_policy} · {data.backup.target}
              </p>
            </div>
          </div>
        </section>

        {/* Storage & SMART Row */}
        <section className="mt-6 rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
            <HardDrive className="h-4 w-4 text-sky-400" /> Storage & SMART Health
          </h2>
          {diskTrend.length > 0 && (
            <div className="mt-2 max-w-xs">
              <p className="text-[11px] text-slate-500">Fullest disk, recent trend</p>
              <Sparkline values={diskTrend} strokeColor="#38bdf8" label="Fullest disk usage trend" />
            </div>
          )}
          <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2">
            {data.storage.map((disk) => (
              <div
                key={`${disk.device}-${disk.mount}`}
                className="rounded-xl border border-slate-800 bg-slate-950/70 p-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="font-mono text-sm font-semibold text-white">
                      {disk.mount}
                    </span>
                    <span className="ml-2 font-mono text-xs text-slate-500">{disk.device}</span>
                    <p className="text-xs text-slate-400">{disk.model}</p>
                  </div>
                  <div className="flex items-center gap-2">
                    {disk.temp_c !== null && (
                      <span className="inline-flex items-center gap-1 rounded-md bg-slate-800 px-2 py-0.5 font-mono text-xs text-slate-300">
                        <Thermometer className="h-3 w-3 text-amber-400" />
                        {disk.temp_c} °C
                      </span>
                    )}
                    <span
                      className={`rounded-md px-2 py-0.5 font-mono text-xs font-semibold ${
                        disk.smart_status === "PASSED"
                          ? "bg-emerald-500/15 text-emerald-300"
                          : "bg-amber-500/15 text-amber-300"
                      }`}
                    >
                      SMART {disk.smart_status}
                    </span>
                  </div>
                </div>
                <div className="mt-3">
                  <div className="mb-1.5 flex justify-between text-xs text-slate-400">
                    <span>
                      {disk.used_gb.toFixed(1)} GB / {disk.total_gb.toFixed(1)} GB
                    </span>
                    <span className="font-mono">{disk.used_percent.toFixed(1)}%</span>
                  </div>
                  <ProgressBar
                    percent={disk.used_percent}
                    colorClass={disk.used_percent > 85 ? "bg-rose-500" : "bg-sky-400"}
                  />
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* Docker Containers Table */}
        <section className="mt-6 rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
              <Box className="h-4 w-4 text-teal-400" /> Docker Containers (
              {filteredContainers.length})
            </h2>
            <div className="flex flex-wrap items-center gap-2">
              <div className="relative w-full sm:w-56">
                <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
                <input
                  ref={searchRef}
                  type="search"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Filter container or image..."
                  aria-label="Search containers by name or image"
                  aria-keyshortcuts={SHORTCUT_KEYS.search}
                  title={`Search containers (${SHORTCUT_KEYS.search})`}
                  className="peer w-full rounded-lg border border-slate-700 bg-slate-950 py-1.5 pl-8 pr-7 text-xs text-slate-200 placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
                />
                <span className="pointer-events-none absolute right-2 top-1.5 peer-focus:hidden">
                  <Kbd>{SHORTCUT_KEYS.search}</Kbd>
                </span>
              </div>
              <select
                aria-label="Sort containers"
                value={sort}
                onChange={(e) => setSort(e.target.value as ContainerSort)}
                className="cursor-pointer rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-xs text-slate-200 focus:border-emerald-500 focus:outline-none"
              >
                {CONTAINER_SORTS.map(({ key, label }) => (
                  <option key={key} value={key}>
                    {label}
                  </option>
                ))}
              </select>
              <div role="group" aria-label="Filter containers by status" className="flex flex-wrap gap-1.5">
                {CONTAINER_FILTERS.map(({ key, label }) => (
                  <button
                    key={key}
                    type="button"
                    onClick={() => setFilter(key)}
                    aria-pressed={filter === key}
                    className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium transition ${
                      filter === key
                        ? "bg-emerald-600 text-white"
                        : "border border-slate-700 bg-slate-950 text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    {label}
                    <span
                      className={`rounded-full px-1.5 font-mono text-[10px] ${
                        filter === key
                          ? "bg-emerald-700/70 text-emerald-50"
                          : key === "issues" && filterCounts.issues > 0
                            ? "bg-rose-500/15 text-rose-300"
                            : "bg-slate-800 text-slate-400"
                      }`}
                    >
                      {filterCounts[key]}
                    </span>
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 text-[11px] uppercase tracking-wider text-slate-400">
                <tr>
                  <th className="py-2.5 pr-4">Container</th>
                  <th className="py-2.5 pr-4">Image</th>
                  <th className="py-2.5 pr-4">Status</th>
                  <th className="py-2.5 pr-4">State</th>
                  <th className="py-2.5">Health</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {filteredContainers.map((c) => (
                  <tr key={c.name} className="hover:bg-slate-800/30">
                    <td className="py-2.5 pr-4 font-mono font-semibold text-white">{c.name}</td>
                    <td className="py-2.5 pr-4 font-mono text-slate-400">{c.image}</td>
                    <td className="py-2.5 pr-4 text-slate-300">{c.status}</td>
                    <td className="py-2.5 pr-4">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                          c.state === "running"
                            ? "bg-emerald-500/15 text-emerald-300"
                            : "bg-rose-500/15 text-rose-300"
                        }`}
                      >
                        {c.state}
                      </span>
                    </td>
                    <td className="py-2.5">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                          c.health === "healthy"
                            ? "bg-teal-500/15 text-teal-300"
                            : c.health === "unhealthy"
                              ? "bg-rose-500/15 text-rose-300"
                              : "bg-slate-800 text-slate-400"
                        }`}
                      >
                        {c.health}
                      </span>
                    </td>
                  </tr>
                ))}
                {filteredContainers.length === 0 && (
                  <tr>
                    <td colSpan={5} className="py-6 text-center text-slate-500">
                      No containers match the current search and filter.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      </div>
      {helpOpen && <ShortcutsHelp onClose={() => setHelpOpen(false)} />}
    </div>
  );
}