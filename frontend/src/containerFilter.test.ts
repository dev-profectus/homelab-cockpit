import { describe, expect, it } from "vitest";
import {
  CONTAINER_FILTERS,
  countByFilter,
  filterContainers,
  hasIssue,
  matchesFilter,
  matchesQuery,
} from "./containerFilter";
import type { ContainerInfo } from "./types";

const c = (name: string, image: string, state: string, health: string): ContainerInfo => ({
  name,
  image,
  state,
  status: state === "running" ? "Up 2 days" : "Exited (1) 3 hours ago",
  health,
});

const CONTAINERS: ContainerInfo[] = [
  c("caddy", "caddy:2.9", "running", "healthy"),
  c("vaultwarden", "vaultwarden/server:1.33.2", "running", "unhealthy"),
  c("jellyfin", "jellyfin/jellyfin:10.10", "exited", "none"),
  c("adguardhome", "adguard/adguardhome:v0.107", "running", "none"),
  c("restic-backup", "restic/restic:0.17", "restarting", "starting"),
];

const names = (list: ContainerInfo[]) => list.map((x) => x.name);

describe("matchesQuery", () => {
  it("matches name or image, case-insensitive and trimmed", () => {
    expect(matchesQuery(CONTAINERS[1], "VAULT")).toBe(true);
    expect(matchesQuery(CONTAINERS[2], "  jellyfin/ ")).toBe(true);
    expect(matchesQuery(CONTAINERS[3], "v0.107")).toBe(true);
    expect(matchesQuery(CONTAINERS[0], "nginx")).toBe(false);
  });

  it("treats an empty or blank query as a match", () => {
    expect(matchesQuery(CONTAINERS[0], "")).toBe(true);
    expect(matchesQuery(CONTAINERS[0], "   ")).toBe(true);
  });
});

describe("hasIssue", () => {
  it.each([
    ["running + healthy", c("a", "i", "running", "healthy"), false],
    ["running + no healthcheck", c("a", "i", "running", "none"), false],
    ["running + starting", c("a", "i", "running", "starting"), false],
    ["running + unhealthy", c("a", "i", "running", "unhealthy"), true],
    ["exited", c("a", "i", "exited", "none"), true],
    ["restarting", c("a", "i", "restarting", "starting"), true],
    ["paused", c("a", "i", "paused", "healthy"), true],
    ["upper-case state", c("a", "i", "RUNNING", "UNHEALTHY"), true],
  ])("%s", (_label, container, expected) => {
    expect(hasIssue(container)).toBe(expected);
  });
});

describe("filterContainers", () => {
  it("returns everything for 'all' with an empty query", () => {
    expect(filterContainers(CONTAINERS, "", "all")).toEqual(CONTAINERS);
  });

  it("filters by status", () => {
    expect(names(filterContainers(CONTAINERS, "", "running"))).toEqual([
      "caddy",
      "vaultwarden",
      "adguardhome",
    ]);
    expect(names(filterContainers(CONTAINERS, "", "issues"))).toEqual([
      "vaultwarden",
      "jellyfin",
      "restic-backup",
    ]);
  });

  it("combines the text query with the status filter", () => {
    expect(names(filterContainers(CONTAINERS, "server", "issues"))).toEqual(["vaultwarden"]);
    expect(names(filterContainers(CONTAINERS, "jelly", "running"))).toEqual([]);
    expect(names(filterContainers(CONTAINERS, "jelly", "issues"))).toEqual(["jellyfin"]);
    expect(names(filterContainers(CONTAINERS, "restic", "running"))).toEqual([]);
    expect(names(filterContainers(CONTAINERS, "RESTIC", "all"))).toEqual(["restic-backup"]);
  });

  it("does not mutate the input list", () => {
    const copy = [...CONTAINERS];
    filterContainers(CONTAINERS, "caddy", "running");
    expect(CONTAINERS).toEqual(copy);
  });

  it("matchesFilter agrees with filterContainers", () => {
    for (const { key } of CONTAINER_FILTERS) {
      expect(filterContainers(CONTAINERS, "", key)).toEqual(
        CONTAINERS.filter((x) => matchesFilter(x, key))
      );
    }
  });
});

describe("countByFilter", () => {
  it("counts each pill for the current query", () => {
    expect(countByFilter(CONTAINERS, "")).toEqual({ all: 5, running: 3, issues: 3 });
    expect(countByFilter(CONTAINERS, "vault")).toEqual({ all: 1, running: 1, issues: 1 });
    expect(countByFilter(CONTAINERS, "zzz")).toEqual({ all: 0, running: 0, issues: 0 });
    expect(countByFilter([], "")).toEqual({ all: 0, running: 0, issues: 0 });
  });
});

describe("CONTAINER_FILTERS", () => {
  it("exposes the three pills in display order", () => {
    expect(CONTAINER_FILTERS.map((f) => f.label)).toEqual([
      "All",
      "Running",
      "Unhealthy / Stopped",
    ]);
  });
});
