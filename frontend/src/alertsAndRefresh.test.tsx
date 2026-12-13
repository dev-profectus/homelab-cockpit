import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import { AlertsBanner, collectAlerts, parseBackupTimestamp } from "./components/AlertsBanner";
import { DEFAULT_REFRESH, loadRefresh, REFRESH_STORAGE_KEY } from "./refreshInterval";
import type { ContainerInfo, DiskHealth, OverviewResponse } from "./types";

const NOW = Date.parse("2026-12-13T12:00:00Z");
const hoursAgo = (hours: number) => new Date(NOW - hours * 3_600_000).toISOString();

const disk = (over: Partial<DiskHealth> = {}): DiskHealth => ({
  device: "/dev/sda",
  mount: "/data",
  model: "HDD",
  used_gb: 100,
  total_gb: 1000,
  used_percent: 10,
  temp_c: 30,
  smart_status: "PASSED",
  ...over,
});

const container = (name: string, state = "running", health = "healthy"): ContainerInfo => ({
  name,
  image: `${name}:1`,
  state,
  status: state,
  health,
});

const healthy = (over: Partial<OverviewResponse> = {}): OverviewResponse => ({
  mode: "demo",
  version: "1.3.0",
  generated_at: new Date(NOW).toISOString(),
  snapshot_age_seconds: 5,
  snapshot_stale: false,
  host: {
    hostname: "homelab-test",
    os_name: "Ubuntu",
    uptime_human: "1d",
    cpu_percent: 10,
    ram_used_gb: 4,
    ram_total_gb: 16,
    cpu_temp_c: null,
    battery_percent: null,
    battery_limit_percent: null,
  },
  containers: [container("caddy"), container("beszel", "running", "none")],
  storage: [disk()],
  backup: {
    engine: "Restic",
    last_snapshot_at: hoursAgo(9),
    status: "healthy",
    retention_policy: "14d",
    target: "Cloud",
  },
  adguard: {
    reachable: true,
    total_queries: 1,
    blocked_queries: 0,
    blocked_percent: 0,
    avg_processing_ms: 1,
  },
  soc: { reachable: true, service_version: null, active_cooldown_alerts: 0, monitored_sources: [] },
  gpu: {
    name: "GPU",
    state: "sleeping",
    loaded_models: [],
    wol_configured: false,
    auto_sleep_policy: "S3",
  },
  history: [],
  ...over,
});

const ids = (data: OverviewResponse) => collectAlerts(data, NOW).map((a) => [a.id, a.severity]);
const withRam = (used: number) =>
  healthy({ host: { ...healthy().host, ram_used_gb: used, ram_total_gb: 100 } });
const withBackup = (over: Partial<OverviewResponse["backup"]>) =>
  healthy({ backup: { ...healthy().backup, ...over } });

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe("AlertsBanner", () => {
  it("renders nothing for a healthy system", () => {
    const { container: root } = render(<AlertsBanner data={healthy()} now={NOW} />);
    expect(root.innerHTML).toBe("");
  });

  it("does not treat unknown SMART or an unconfigured backup as failures", () => {
    const data = healthy({
      storage: [disk({ smart_status: "UNKNOWN" })],
      backup: { ...healthy().backup, status: "unknown", last_snapshot_at: null },
      containers: [container("app", "running", "starting")],
    });
    expect(ids(data)).toEqual([]);
  });

  it("flags a failing SMART disk as critical", () => {
    const data = healthy({ storage: [disk({ smart_status: "FAILED" })] });
    expect(ids(data)).toEqual([["smart-/dev/sda", "critical"]]);
  });

  it.each([
    [85, []],
    [85.1, [["disk-/data", "warning"]]],
    [95.1, [["disk-/data", "critical"]]],
  ])("disk usage at %s%%", (used_percent, expected) => {
    expect(ids(healthy({ storage: [disk({ used_percent })] }))).toEqual(expected);
  });

  it.each([
    [90, []],
    [91, [["ram", "warning"]]],
    [98, [["ram", "critical"]]],
  ])("memory usage at %s%%", (used, expected) => {
    expect(ids(withRam(used))).toEqual(expected);
  });

  it.each([
    [26, []],
    [27, [["backup-late", "warning"]]],
    [49, [["backup-late", "critical"]]],
  ])("backup taken %s hours ago", (hours, expected) => {
    expect(ids(withBackup({ last_snapshot_at: hoursAgo(hours) }))).toEqual(expected);
  });

  it("flags a failed backup run even when it just happened", () => {
    expect(ids(withBackup({ status: "degraded" }))).toEqual([["backup-failed", "critical"]]);
  });

  it("warns when the backup timestamp cannot be read", () => {
    expect(ids(withBackup({ last_snapshot_at: "yesterday" }))).toEqual([
      ["backup-unreadable", "warning"],
    ]);
  });

  it("reads ISO and legacy systemd backup timestamps", () => {
    const utc = Date.parse("2026-12-13T03:00:12Z");
    expect(parseBackupTimestamp("2026-12-13T03:00:12+00:00")).toBe(utc);
    expect(parseBackupTimestamp("Sun 2026-12-13 03:00:12 UTC")).toBe(utc);
    expect(parseBackupTimestamp("Sun 2026-12-13 03:00:12 WET")).toBe(
      Date.parse("2026-12-13T03:00:12")
    );
    expect(parseBackupTimestamp("n/a")).toBeNull();
  });

  it("separates unhealthy and stopped containers, critical first", () => {
    const data = healthy({
      containers: [
        container("job", "exited", "none"),
        container("vault", "running", "unhealthy"),
        container("zombie", "dead", "none"),
      ],
    });
    render(<AlertsBanner data={data} now={NOW} />);
    const items = within(
      screen.getByRole("region", { name: /System health alerts/i })
    ).getAllByRole("listitem");
    expect(items.map((li) => li.getAttribute("data-severity"))).toEqual(["critical", "warning"]);
    expect(items[0].textContent).toContain("Unhealthy containers: vault");
    expect(items[1].textContent).toContain("Stopped containers: job, zombie");
  });
});

describe("auto-refresh selector", () => {
  let fetchMock: ReturnType<typeof vi.fn>;
  const calls = () => fetchMock.mock.calls.filter(([url]) => url === "/api/overview").length;
  const select = () =>
    screen.getByRole("combobox", { name: /Auto-refresh interval/i }) as HTMLSelectElement;

  beforeEach(() => {
    vi.useFakeTimers();
    fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => healthy() });
    vi.stubGlobal("fetch", fetchMock);
  });

  const renderApp = async () => {
    render(<App />);
    await act(() => vi.advanceTimersByTimeAsync(0));
  };
  const elapse = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

  it("polls every 15 seconds by default", async () => {
    await renderApp();
    expect(select().value).toBe(DEFAULT_REFRESH);
    await elapse(14_999);
    expect(calls()).toBe(1);
    await elapse(1);
    expect(calls()).toBe(2);
  });

  it("applies a new interval, persists it and stops when paused", async () => {
    await renderApp();

    fireEvent.change(select(), { target: { value: "60" } });
    expect(localStorage.getItem(REFRESH_STORAGE_KEY)).toBe("60");
    await elapse(59_999);
    expect(calls()).toBe(1);
    await elapse(1);
    expect(calls()).toBe(2);

    fireEvent.change(select(), { target: { value: "paused" } });
    expect(localStorage.getItem(REFRESH_STORAGE_KEY)).toBe("paused");
    await elapse(600_000);
    expect(calls()).toBe(2);
  });

  it("restores the stored choice", async () => {
    localStorage.setItem(REFRESH_STORAGE_KEY, "30");
    await renderApp();
    expect(select().value).toBe("30");
    await elapse(30_000);
    expect(calls()).toBe(2);
  });

  it("ignores a tampered stored value", () => {
    localStorage.setItem(REFRESH_STORAGE_KEY, "1");
    expect(loadRefresh()).toBe(DEFAULT_REFRESH);
  });

  it("keeps working when localStorage throws", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new DOMException("blocked", "SecurityError");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("full", "QuotaExceededError");
    });
    await renderApp();
    expect(select().value).toBe(DEFAULT_REFRESH);
    fireEvent.change(select(), { target: { value: "30" } });
    expect(select().value).toBe("30");
    await elapse(30_000);
    expect(calls()).toBe(2);
  });
});
