import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import type { OverviewResponse } from "./types";

const overview: OverviewResponse = {
  mode: "demo",
  version: "1.6.1",
  generated_at: "2026-12-13T12:00:00Z",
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
  containers: [],
  storage: [],
  backup: {
    engine: "Restic",
    last_snapshot_at: null,
    status: "unknown",
    retention_policy: "14d",
    target: "Cloud",
  },
  adguard: {
    reachable: false,
    total_queries: 0,
    blocked_queries: 0,
    blocked_percent: 0,
    avg_processing_ms: 0,
  },
  soc: {
    reachable: false,
    service_version: null,
    active_cooldown_alerts: 0,
    monitored_sources: [],
  },
  gpu: {
    name: "GPU",
    state: "sleeping",
    loaded_models: [],
    wol_configured: false,
    auto_sleep_policy: "-",
  },
  history: [],
};

const reply = (status: number, body: unknown) =>
  Promise.resolve(new Response(JSON.stringify(body), { status }));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("a refresh that fails after the first load", () => {
  it("says the figures are old, until a refresh works again", async () => {
    let status = 200;
    vi.stubGlobal(
      "fetch",
      vi.fn(() => reply(status, overview))
    );
    render(<App />);
    const refresh = await screen.findByRole("button", { name: /^Refresh/ });
    expect(screen.queryByRole("alert")).toBeNull();

    status = 502;
    await act(async () => void fireEvent.click(refresh));
    expect((await screen.findByRole("alert")).textContent).toContain("HTTP 502");
    expect(screen.getByText(/homelab-test/)).toBeTruthy();

    status = 200;
    await act(async () => void fireEvent.click(refresh));
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
