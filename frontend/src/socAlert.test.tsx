import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import { AlertsBanner, collectAlerts } from "./components/AlertsBanner";
import type { OverviewResponse } from "./types";

const overview = (socAlerts: number): OverviewResponse =>
  ({
    host: { ram_used_gb: 1, ram_total_gb: 16 },
    storage: [],
    containers: [],
    backup: { status: "healthy", last_snapshot_at: null },
    soc: { reachable: true, active_cooldown_alerts: socAlerts },
  }) as unknown as OverviewResponse;

afterEach(cleanup);

test("active Mini-SOC alerts are critical and counted", () => {
  render(<AlertsBanner data={overview(2)} />);
  expect(screen.getByText("Mini-SOC has 2 active HIGH/CRITICAL alert(s)")).toBeTruthy();
  expect(screen.getByText("1 active alert")).toBeTruthy();
  expect(screen.getByRole("listitem").getAttribute("data-severity")).toBe("critical");
});

test("a quiet Mini-SOC shows no banner", () => {
  const { container } = render(<AlertsBanner data={overview(0)} />);
  expect(container.innerHTML).toBe("");
  expect(collectAlerts(overview(0))).toEqual([]);
});
