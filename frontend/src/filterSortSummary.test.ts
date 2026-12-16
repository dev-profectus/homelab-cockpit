import { describe, expect, it } from "vitest";
import { countByFilter, filterContainers } from "./containerFilter";
import { sortContainers } from "./containerSort";
import { formatHealthMarkdown } from "./healthMarkdown";
import type { ContainerInfo, OverviewResponse } from "./types";

const NOW = Date.parse("2026-12-16T12:00:00Z");

const c = (name: string, status: string, health = "none"): ContainerInfo => ({
  name,
  image: `registry/${name}:1`,
  state: status.startsWith("Up") ? "running" : "exited",
  status,
  health,
});

const LIST = [
  c("web-b", "Up 2 days"),
  c("db", "Exited (1) 1 hour ago"),
  c("web-a", "Up 3 weeks", "unhealthy"),
];
const names = (list: ContainerInfo[]) => list.map((x) => x.name);

const snapshot = (over: Partial<OverviewResponse> = {}): OverviewResponse => ({
  mode: "live",
  version: "1.4.0",
  generated_at: new Date(NOW).toISOString(),
  snapshot_age_seconds: 300,
  snapshot_stale: false,
  host: {
    hostname: "demo",
    os_name: "Linux",
    uptime_human: "1d",
    cpu_percent: 1,
    ram_used_gb: 0,
    ram_total_gb: 0,
    cpu_temp_c: 40,
    battery_percent: null,
    battery_limit_percent: null,
  },
  containers: [],
  storage: [],
  backup: {
    engine: "Restic",
    last_snapshot_at: null,
    status: "something-else",
    retention_policy: "14d",
    target: "offsite",
  },
  adguard: {
    reachable: true,
    total_queries: 0,
    blocked_queries: 0,
    blocked_percent: 0,
    avg_processing_ms: 0,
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

describe("filtering combined with sorting", () => {
  it("sorts only what the search and the pill kept", () => {
    const web = filterContainers(LIST, "web", "all");
    expect(names(sortContainers(web, "name"))).toEqual(["web-a", "web-b"]);
    expect(names(sortContainers(web, "uptime"))).toEqual(["web-a", "web-b"]);
    expect(names(sortContainers(filterContainers(LIST, "", "issues"), "issues"))).toEqual([
      "web-a",
      "db",
    ]);
  });

  it("keeps the pill counts independent of the order", () => {
    expect(countByFilter(sortContainers(LIST, "uptime"), "")).toEqual(countByFilter(LIST, ""));
  });

  it("matches on the image too and returns an empty list when nothing matches", () => {
    expect(names(filterContainers(LIST, "REGISTRY/db", "all"))).toEqual(["db"]);
    expect(sortContainers(filterContainers(LIST, "nothing", "all"), "name")).toEqual([]);
  });
});

describe("formatHealthMarkdown edge cases", () => {
  it("copes with empty lists, zero RAM and unknown values", () => {
    const md = formatHealthMarkdown(snapshot(), NOW);
    expect(md).toContain("- RAM: 0.0 / 0.0 GB (0%)");
    expect(md).toContain("- Status: unknown");
    expect(md).toContain("- Last snapshot: none recorded");
    expect(md).toContain("0 total, 0 running, 0 unhealthy, 0 needing attention");
    expect(md).toContain("- CPU: 1.0% (40 °C)");
  });

  it("marks demo data and keeps alerts ahead of the stale warning in the title", () => {
    const md = formatHealthMarkdown(
      snapshot({ mode: "demo", snapshot_stale: true, containers: LIST }),
      NOW
    );
    expect(md).toContain("# Homelab health: 2 alert(s)");
    expect(md).toContain("(demo data)");
    expect(md).toContain("Warning: telemetry snapshot is 300s old.");
  });

  it("reports an unreadable backup time", () => {
    const md = formatHealthMarkdown(
      snapshot({ backup: { ...snapshot().backup, last_snapshot_at: "yesterday" } }),
      NOW
    );
    expect(md).toContain("- Last snapshot: none recorded");
    expect(md).toContain("- WARNING: Restic backup timestamp is unreadable");
  });
});
