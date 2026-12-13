import { hasIssue } from "./containerFilter";
import type { ContainerInfo } from "./types";

export type ContainerSort = "name" | "issues" | "uptime";

export const CONTAINER_SORTS: readonly { key: ContainerSort; label: string }[] = [
  { key: "name", label: "Name A–Z" },
  { key: "issues", label: "Problems first" },
  { key: "uptime", label: "Longest uptime" },
];

const UNIT_SECONDS: Record<string, number> = {
  second: 1,
  minute: 60,
  hour: 3_600,
  day: 86_400,
  week: 604_800,
  month: 2_592_000,
  year: 31_536_000,
};

/**
 * Uptime read from Docker's human status ("Up 3 days", "Up About an hour (healthy)"),
 * or null when the container is not up.
 */
export function uptimeSeconds(status: string): number | null {
  if (/^up less than a second/i.test(status)) return 0;
  const match = /^up (?:about )?(\d+|an?) (second|minute|hour|day|week|month|year)s?\b/i.exec(status);
  if (!match) return null;
  const amount = Number(match[1]);
  return (Number.isNaN(amount) ? 1 : amount) * UNIT_SECONDS[match[2].toLowerCase()];
}

const byName = (a: ContainerInfo, b: ContainerInfo) => a.name.localeCompare(b.name);

/** 0: unhealthy, 1: not running, 2: fine. */
const issueRank = (c: ContainerInfo) =>
  c.health.toLowerCase() === "unhealthy" ? 0 : hasIssue(c) ? 1 : 2;

const COMPARATORS: Record<ContainerSort, (a: ContainerInfo, b: ContainerInfo) => number> = {
  name: byName,
  issues: (a, b) => issueRank(a) - issueRank(b) || byName(a, b),
  // Containers that are not up go last.
  uptime: (a, b) => (uptimeSeconds(b.status) ?? -1) - (uptimeSeconds(a.status) ?? -1) || byName(a, b),
};

/** Sorted copy; the input order is left untouched. */
export function sortContainers(
  containers: readonly ContainerInfo[],
  sort: ContainerSort
): ContainerInfo[] {
  return [...containers].sort(COMPARATORS[sort]);
}
