import type { ContainerInfo } from "./types";

export type ContainerFilter = "all" | "running" | "issues";

export const CONTAINER_FILTERS: readonly { key: ContainerFilter; label: string }[] = [
  { key: "all", label: "All" },
  { key: "running", label: "Running" },
  { key: "issues", label: "Unhealthy / Stopped" },
];

const isRunning = (c: ContainerInfo): boolean => c.state.toLowerCase() === "running";

/** A container needs attention when it is not running or its healthcheck reports unhealthy. */
export function hasIssue(c: ContainerInfo): boolean {
  return !isRunning(c) || c.health.toLowerCase() === "unhealthy";
}

/** Case-insensitive substring match on container name or image; an empty query matches all. */
export function matchesQuery(c: ContainerInfo, query: string): boolean {
  const q = query.trim().toLowerCase();
  return !q || c.name.toLowerCase().includes(q) || c.image.toLowerCase().includes(q);
}

export function matchesFilter(c: ContainerInfo, filter: ContainerFilter): boolean {
  if (filter === "running") return isRunning(c);
  if (filter === "issues") return hasIssue(c);
  return true;
}

export function filterContainers(
  containers: readonly ContainerInfo[],
  query: string,
  filter: ContainerFilter
): ContainerInfo[] {
  return containers.filter((c) => matchesQuery(c, query) && matchesFilter(c, filter));
}

/** Number of containers each pill would show for the current search text. */
export function countByFilter(
  containers: readonly ContainerInfo[],
  query: string
): Record<ContainerFilter, number> {
  const matching = containers.filter((c) => matchesQuery(c, query));
  return {
    all: matching.length,
    running: matching.filter(isRunning).length,
    issues: matching.filter(hasIssue).length,
  };
}
