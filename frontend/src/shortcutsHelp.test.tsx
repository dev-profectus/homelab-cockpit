import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import type { OverviewResponse } from "./types";

const snapshot: OverviewResponse = {
  mode: "demo",
  version: "1.4.0",
  generated_at: "2026-12-14T12:00:00Z",
  snapshot_age_seconds: 5,
  snapshot_stale: false,
  host: {
    hostname: "demo",
    os_name: "Ubuntu",
    uptime_human: "1d",
    cpu_percent: 10,
    ram_used_gb: 4,
    ram_total_gb: 16,
    cpu_temp_c: null,
    battery_percent: null,
    battery_limit_percent: null,
  },
  containers: [],
  storage: [],
  backup: {
    engine: "Restic",
    last_snapshot_at: null,
    status: "healthy",
    retention_policy: "14d",
    target: "offsite",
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
};

const fetchMock = vi.fn();

beforeEach(() => {
  window.localStorage.clear();
  fetchMock.mockReset().mockResolvedValue({ ok: true, status: 200, json: async () => snapshot });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const openButton = () => screen.findByRole("button", { name: "Keyboard shortcuts" });
const dialog = () => screen.queryByRole("dialog", { name: "Keyboard shortcuts" });
const press = (key: string, target: Element = document.body) => fireEvent.keyDown(target, { key });

describe("keyboard shortcuts help", () => {
  it("opens with '?', lists the shortcuts and closes with Escape", async () => {
    render(<App />);
    await openButton();
    expect(dialog()).toBeNull();

    press("?");
    const text = dialog()?.textContent ?? "";
    for (const entry of ["Refresh telemetry", "Search containers", "Export JSON snapshot", "Esc"]) {
      expect(text).toContain(entry);
    }

    press("Escape");
    expect(dialog()).toBeNull();
  });

  it("opens from the header button and gives the focus back on close", async () => {
    render(<App />);
    const button = await openButton();
    button.focus();
    fireEvent.click(button);
    const close = screen.getByRole("button", { name: "Close keyboard shortcuts" });
    expect(document.activeElement).toBe(close);

    press("Tab", close);
    expect(document.activeElement).toBe(close);

    press("Escape", close);
    expect(dialog()).toBeNull();
    expect(document.activeElement).toBe(button);
  });

  it("closes on a click outside, the close button or a second '?'", async () => {
    render(<App />);
    const button = await openButton();

    fireEvent.click(button);
    fireEvent.click(screen.getByRole("dialog"));
    expect(dialog()).not.toBeNull();
    fireEvent.click(screen.getByRole("dialog").parentElement as HTMLElement);
    expect(dialog()).toBeNull();

    fireEvent.click(button);
    fireEvent.click(screen.getByRole("button", { name: "Close keyboard shortcuts" }));
    expect(dialog()).toBeNull();

    press("?");
    press("?");
    expect(dialog()).toBeNull();
  });

  it("ignores '?' while typing and blocks the other shortcuts while open", async () => {
    render(<App />);
    await openButton();
    const search = screen.getByRole("searchbox", { name: /Search containers/i });

    press("?", search);
    expect(dialog()).toBeNull();

    press("?");
    const calls = fetchMock.mock.calls.length;
    press("r");
    press("/");
    expect(fetchMock.mock.calls.length).toBe(calls);
    expect(document.activeElement).not.toBe(search);
  });
});
