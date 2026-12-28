import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { SocAlerts } from "./components/SocAlerts";
import { formatSocReport } from "./socReport";
import type { OverviewResponse, SocAlert } from "./types";

const ALERTS: SocAlert[] = [
  {
    rule_id: "LS002",
    severity: "CRITICAL",
    title: "Possible SSH compromise after repeated failures",
    count: 1,
    notified_at: "2026-12-28T08:00:00+00:00",
  },
  {
    rule_id: "LS001",
    severity: "HIGH",
    title: "SSH brute-force attempt detected",
    count: 3,
    notified_at: "2026-12-28T07:50:00+00:00",
  },
];

const overview = (alerts?: SocAlert[]): OverviewResponse =>
  ({
    mode: "live",
    soc: {
      reachable: true,
      active_cooldown_alerts: (alerts ?? []).reduce((n, a) => n + a.count, 0),
      alerts,
    },
  }) as unknown as OverviewResponse;

const NOW = Date.parse("2026-12-28T08:30:00Z");

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

test("the severity filter narrows the list", () => {
  render(<SocAlerts data={overview(ALERTS)} />);
  const list = () => screen.getByRole("list", { name: "Mini-SOC alerts" });
  expect(within(list()).getAllByRole("listitem")).toHaveLength(2);
  fireEvent.click(screen.getByRole("button", { name: /^High\s*3$/ }));
  expect(within(list()).getAllByRole("listitem")).toHaveLength(1);
  expect(list().textContent).toContain("LS001");
  fireEvent.click(screen.getByRole("button", { name: /^Medium\s*0$/ }));
  expect(screen.getByText("No alerts of this severity.")).toBeTruthy();
});

test("copying sends the filtered report to the clipboard", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  vi.stubGlobal("navigator", { clipboard: { writeText } });
  render(<SocAlerts data={overview(ALERTS)} />);
  fireEvent.click(screen.getByRole("button", { name: /^Critical/ }));
  fireEvent.click(screen.getByRole("button", { name: "Copy report" }));
  await waitFor(() => expect(screen.getByText("Copied")).toBeTruthy());
  const report = writeText.mock.calls[0][0] as string;
  expect(report).toContain("Filter: CRITICAL only");
  expect(report).toContain("LS002");
  expect(report).not.toContain("LS001");
});

test("export downloads a Markdown file", () => {
  const create = vi.fn(() => "blob:report");
  const revoke = vi.fn();
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: create, revokeObjectURL: revoke }));
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  render(<SocAlerts data={overview(ALERTS)} />);
  fireEvent.click(screen.getByRole("button", { name: "Export .md" }));
  expect(click).toHaveBeenCalled();
  expect(revoke).toHaveBeenCalledWith("blob:report");
});

test("the report redacts whatever an unexpected reply carries", () => {
  const hostile: SocAlert[] = [
    {
      rule_id: "LS001|198.51.100.77",
      severity: "<b>",
      title: "from 198.51.100.77 to admin@box.example.org\n# heading",
      count: 2,
      notified_at: "garbage",
    },
  ];
  const report = formatSocReport(overview(hostile), "all", NOW);
  expect(report).not.toContain("198.51.100.77");
  expect(report).not.toContain("example.org");
  expect(report).not.toContain("\n# heading");
  expect(report).toContain("- UNKNOWN OTHER:");
  expect(report).toContain("last notified unknown");
});

test("a reply without the breakdown reads as no alerts", () => {
  render(<SocAlerts data={overview(undefined)} />);
  expect(screen.getByText("No alerts in the last hour.")).toBeTruthy();
  expect(formatSocReport(overview(undefined), "all", NOW)).toContain("- None");
});
