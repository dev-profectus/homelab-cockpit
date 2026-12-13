import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import { CONTAINER_SORTS, sortContainers, uptimeSeconds } from "./containerSort";
import { DENSITY_STORAGE_KEY, loadDensity } from "./density";
import { formatHealthMarkdown, sanitize } from "./healthMarkdown";
import type { ContainerInfo, OverviewResponse } from "./types";

// Documentation-only addresses (RFC 5737 / 3849) and domains (RFC 2606).
const NOW = Date.parse("2026-12-13T12:00:00Z");

const container = (name: string, status = "Up 3 days", health = "healthy"): ContainerInfo => ({
  name,
  image: `${name}:1`,
  state: status.startsWith("Up") ? "running" : "exited",
  status,
  health,
});

const snapshot = (over: Partial<OverviewResponse> = {}): OverviewResponse => ({
  mode: "live",
  version: "1.3.0",
  generated_at: new Date(NOW).toISOString(),
  snapshot_age_seconds: 5,
  snapshot_stale: false,
  host: {
    hostname: "secret-host.example.com",
    os_name: "Ubuntu",
    uptime_human: "1d",
    cpu_percent: 12.34,
    ram_used_gb: 4,
    ram_total_gb: 16,
    cpu_temp_c: null,
    battery_percent: null,
    battery_limit_percent: null,
  },
  containers: [container("caddy"), container("beszel")],
  storage: [
    {
      device: "/dev/sda",
      mount: "/data",
      model: "HDD",
      used_gb: 100,
      total_gb: 1000,
      used_percent: 10,
      temp_c: 30,
      smart_status: "PASSED",
    },
  ],
  backup: {
    engine: "Restic",
    last_snapshot_at: "2026-12-13T03:00:00Z",
    status: "healthy",
    retention_policy: "14d",
    target: "sftp:user@192.0.2.10:/repo",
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

const LIST = [
  container("delta", "Up 2 hours"),
  container("alpha", "Up 3 weeks (healthy)"),
  container("echo", "Exited (0) 5 minutes ago", "none"),
  container("bravo", "Up About a minute", "unhealthy"),
  container("charlie", "Up About an hour"),
];
const names = (list: ContainerInfo[]) => list.map((c) => c.name);

describe("container sorting", () => {
  it("offers the three modes", () => {
    expect(CONTAINER_SORTS.map((s) => s.key)).toEqual(["name", "issues", "uptime"]);
  });

  it("sorts by name, problems and uptime without mutating the input", () => {
    expect(names(sortContainers(LIST, "name"))).toEqual(["alpha", "bravo", "charlie", "delta", "echo"]);
    expect(names(sortContainers(LIST, "issues"))).toEqual(["bravo", "echo", "alpha", "charlie", "delta"]);
    expect(names(sortContainers(LIST, "uptime"))).toEqual(["alpha", "delta", "charlie", "bravo", "echo"]);
    expect(names(LIST)[0]).toBe("delta");
  });

  it.each([
    ["Up Less than a second", 0],
    ["Up 45 seconds", 45],
    ["Up About a minute", 60],
    ["Up About an hour (unhealthy)", 3_600],
    ["Up 2 months", 5_184_000],
    ["Exited (1) 2 days ago", null],
    ["Created", null],
    ["", null],
  ])("reads %j as %s seconds", (status, seconds) => {
    expect(uptimeSeconds(status)).toBe(seconds);
  });
});

describe("formatHealthMarkdown", () => {
  it("summarizes a healthy system without any host detail", () => {
    const md = formatHealthMarkdown(snapshot(), NOW);
    expect(md).toContain("# Homelab health: healthy");
    expect(md).toContain("- CPU: 12.3%");
    expect(md).toContain("- RAM: 4.0 / 16.0 GB (25%)");
    expect(md).toContain("- /data: 10.0% of 1000 GB, SMART PASSED");
    expect(md).toContain("- Status: healthy");
    expect(md).toContain("2 total, 2 running, 0 unhealthy, 0 needing attention");
    expect(md).not.toContain("## Alerts");
    for (const secret of ["secret-host", "example.com", "192.0.2.10", "user@", "sftp"]) {
      expect(md).not.toContain(secret);
    }
  });

  it("lists the alerts when something is wrong", () => {
    const md = formatHealthMarkdown(
      snapshot({
        containers: [container("caddy", "Up 1 day", "unhealthy")],
        backup: { ...snapshot().backup, status: "degraded" },
      }),
      NOW
    );
    expect(md).toContain("# Homelab health: 2 alert(s)");
    expect(md).toContain("- CRITICAL: The last Restic backup run failed");
    expect(md).toContain("- CRITICAL: Unhealthy containers: caddy");
  });

  it("flags stale telemetry instead of calling it healthy", () => {
    const md = formatHealthMarkdown(snapshot({ snapshot_stale: true }), NOW);
    expect(md).toContain("# Homelab health: stale telemetry");
  });

  it.each([
    "https://user:pw@example.com/x?token=abc",
    "192.0.2.10:/export",
    "2001:db8::1",
    "nas.example.org:/export",
    "not-a-real-token-only-a-long-placeholder-value",
  ])("redacts %s", (secret) => {
    const out = sanitize(`/mnt/${secret}`);
    expect(out).not.toContain(secret);
    expect(out).toMatch(/\[(url|ip|host|redacted)\]/);
  });

  it("does not let a value add lines or Markdown", () => {
    expect(sanitize("a\n# title `x`")).toBe("a \\# title \\`x\\`");
  });
});

describe("density and header actions", () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => snapshot() })
    );
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  const toggle = async () => screen.findByRole("button", { name: "Compact" });
  const root = () => document.querySelector("[data-density]")?.getAttribute("data-density");

  it("persists compact mode across mounts", async () => {
    render(<App />);
    const button = await toggle();
    expect(root()).toBe("comfortable");
    fireEvent.click(button);
    expect(root()).toBe("compact");
    expect(window.localStorage.getItem(DENSITY_STORAGE_KEY)).toBe("compact");

    cleanup();
    render(<App />);
    expect((await toggle()).getAttribute("aria-pressed")).toBe("true");
    expect(root()).toBe("compact");
  });

  it("still toggles when storage is blocked", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    expect(loadDensity()).toBe("comfortable");
    render(<App />);
    fireEvent.click(await toggle());
    expect(root()).toBe("compact");
  });

  it("copies the summary", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    render(<App />);
    const button = await screen.findByRole("button", { name: "Copy MD" });
    await act(async () => {
      fireEvent.click(button);
    });
    expect(writeText.mock.calls[0][0]).toContain("# Homelab health:");
    expect(button.textContent).toBe("Copied");
  });
});
