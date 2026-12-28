import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import type { OverviewResponse } from "./types";

const MOCK_OVERVIEW: OverviewResponse = {
  mode: "demo",
  version: "1.0.0",
  generated_at: "2026-12-01T23:00:00Z",
  snapshot_age_seconds: 150,
  snapshot_stale: true,
  host: {
    hostname: "homelab-test",
    os_name: "Ubuntu 26.04.1 LTS",
    uptime_human: "5d 02h",
    cpu_percent: 12.5,
    ram_used_gb: 5.0,
    ram_total_gb: 16.0,
    cpu_temp_c: 44,
    battery_percent: 59,
    battery_limit_percent: 60,
  },
  containers: [
    {
      name: "caddy",
      image: "caddy:2",
      state: "running",
      status: "Up 5 days",
      health: "healthy",
    },
    {
      name: "vaultwarden",
      image: "vaultwarden/server:1.33.2",
      state: "running",
      status: "Up 2 days",
      health: "healthy",
    },
  ],
  storage: [
    {
      device: "/dev/sdb",
      mount: "/",
      model: "SATA SSD",
      used_gb: 33.0,
      total_gb: 98.0,
      used_percent: 33.7,
      temp_c: 25,
      smart_status: "PASSED",
    },
  ],
  backup: {
    engine: "Restic + Rclone (AES-256)",
    last_snapshot_at: "2026-12-01T03:03:00Z",
    status: "healthy",
    retention_policy: "14d / 4w / 6m",
    target: "Encrypted Offsite Cloud",
  },
  adguard: {
    reachable: true,
    total_queries: 10000,
    blocked_queries: 1500,
    blocked_percent: 15.0,
    avg_processing_ms: 4.1,
  },
  soc: {
    reachable: true,
    service_version: "1.0.0",
    active_cooldown_alerts: 0,
    monitored_sources: ["/var/log/auth.log"],
  },
  gpu: {
    name: "RTX 3080 Worker",
    state: "sleeping",
    loaded_models: [],
    wol_configured: true,
    auto_sleep_policy: "S3 Sleep after 10 min idle",
  },
  history: [
    { timestamp: "2026-12-01T22:55:00Z", cpu_percent: 10.0, ram_percent: 31.0, adguard_blocked_percent: 14.5 },
    { timestamp: "2026-12-01T23:00:00Z", cpu_percent: 12.5, ram_percent: 31.2, adguard_blocked_percent: 15.0 },
  ],
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Homelab Cockpit App", () => {
  it("renders telemetry cards, sparklines, stale warning, and filters containers", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => MOCK_OVERVIEW,
      })
    );

    render(<App />);

    await waitFor(() => expect(screen.getByText("Homelab Cockpit")).toBeTruthy());
    expect(screen.getAllByTestId("sparkline").length).toBe(3);
    expect(screen.getByText(/Host telemetry snapshot is stale/i)).toBeTruthy();

    const search = screen.getByPlaceholderText(/Filter container or image/i);
    fireEvent.change(search, { target: { value: "vault" } });
    expect(screen.getByText("vaultwarden")).toBeTruthy();
    expect(screen.queryByText("caddy")).toBeNull();
  });

  it("adds a fullest-disk sparkline once the history carries disk readings", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({
          ...MOCK_OVERVIEW,
          history: MOCK_OVERVIEW.history.map((h) => ({ ...h, disk_percent: 33.7 })),
        }),
      })
    );

    render(<App />);

    await waitFor(() => expect(screen.getByLabelText("Fullest disk usage trend")).toBeTruthy());
    expect(screen.getAllByTestId("sparkline").length).toBe(4);
  });

  it("triggers POST /api/gpu/wake when clicking Wake button", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({ ok: true, status: 200, json: async () => MOCK_OVERVIEW })
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => ({
          accepted: true,
          mode: "demo",
          message: "Simulated Wake-on-LAN packet sent.",
          gpu: { ...MOCK_OVERVIEW.gpu, state: "online" },
        }),
      })
      .mockResolvedValueOnce({ ok: true, status: 200, json: async () => MOCK_OVERVIEW });

    vi.stubGlobal("fetch", fetchMock);
    render(<App />);

    await waitFor(() => expect(screen.getByText(/Wake RTX 3080/i)).toBeTruthy());
    fireEvent.click(screen.getByText(/Wake RTX 3080/i));

    await waitFor(() =>
      expect(screen.getByText(/Simulated Wake-on-LAN packet sent/i)).toBeTruthy()
    );
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/gpu/wake",
      expect.objectContaining({ method: "POST", headers: {} })
    );
  });
});
