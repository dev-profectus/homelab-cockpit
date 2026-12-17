import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import type { OverviewResponse } from "./types";

// Documentation-only addresses (RFC 5737) and domains (RFC 2606).
const snapshot = (over: Partial<OverviewResponse> = {}): OverviewResponse => ({
  mode: "live",
  version: "1.4.0",
  generated_at: "2026-12-17T12:00:00Z",
  snapshot_age_seconds: 5,
  snapshot_stale: false,
  host: {
    hostname: "secret-host.example.com",
    os_name: "Linux",
    uptime_human: "1d",
    cpu_percent: 10,
    ram_used_gb: 4,
    ram_total_gb: 16,
    cpu_temp_c: null,
    battery_percent: null,
    battery_limit_percent: null,
  },
  containers: [
    { name: "caddy", image: "caddy:2", state: "running", status: "Up 1 day", health: "healthy" },
  ],
  storage: [],
  backup: {
    engine: "Restic",
    last_snapshot_at: null,
    status: "unknown",
    retention_policy: "14d",
    target: "sftp:user@192.0.2.10:/repo",
  },
  adguard: {
    reachable: true,
    total_queries: 10,
    blocked_queries: 1,
    blocked_percent: 10,
    avg_processing_ms: 1,
  },
  soc: { reachable: true, service_version: "1.4.0", active_cooldown_alerts: 0, monitored_sources: [] },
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

const ok = (body: OverviewResponse) => ({ ok: true, status: 200, json: async () => body });

let fetchMock: ReturnType<typeof vi.fn>;
let execCommand: ReturnType<typeof vi.fn>;

beforeEach(() => {
  fetchMock = vi.fn().mockResolvedValue(ok(snapshot()));
  vi.stubGlobal("fetch", fetchMock);
  // jsdom has no clipboard command; each test decides what the fallback returns.
  execCommand = vi.fn().mockReturnValue(true);
  Object.defineProperty(document, "execCommand", { value: execCommand, configurable: true });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  Reflect.deleteProperty(document, "execCommand");
});

const copyButton = () => screen.findByRole("button", { name: /^(Copy MD|Copied|Copy failed)$/ });
const click = async (button: HTMLElement) => {
  await act(async () => {
    fireEvent.click(button);
  });
};

describe("Copy MD button", () => {
  it("copies the sanitized summary of the snapshot on screen", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    render(<App />);
    const button = await copyButton();
    await click(button);

    expect(writeText).toHaveBeenCalledTimes(1);
    const md = writeText.mock.calls[0][0] as string;
    expect(md).toMatch(/^# Homelab health: healthy\n/);
    expect(md).toContain("1 total, 1 running, 0 unhealthy, 0 needing attention");
    for (const secret of ["secret-host", "example.com", "192.0.2.10", "sftp"]) {
      expect(md).not.toContain(secret);
    }
    expect(button.textContent).toBe("Copied");
    expect(execCommand).not.toHaveBeenCalled();
  });

  it("falls back to a hidden textarea when the async clipboard is refused", async () => {
    vi.stubGlobal("navigator", {
      clipboard: { writeText: vi.fn().mockRejectedValue(new DOMException("denied")) },
    });
    let selected = "";
    execCommand.mockImplementation(() => {
      selected = document.querySelector("textarea")?.value ?? "";
      return true;
    });
    render(<App />);
    const button = await copyButton();
    await click(button);

    expect(execCommand).toHaveBeenCalledWith("copy");
    expect(selected).toMatch(/^# Homelab health:/);
    expect(document.querySelector("textarea")).toBeNull();
    expect(button.textContent).toBe("Copied");
  });

  it("uses the fallback when the clipboard API is missing (plain HTTP)", async () => {
    vi.stubGlobal("navigator", {});
    render(<App />);
    const button = await copyButton();
    await click(button);
    expect(execCommand).toHaveBeenCalledWith("copy");
    expect(button.textContent).toBe("Copied");
  });

  it.each([
    ["returns false", () => false],
    [
      "throws",
      () => {
        throw new Error("blocked");
      },
    ],
  ])("reports a failure when the fallback %s", async (_label, impl) => {
    vi.stubGlobal("navigator", {});
    execCommand.mockImplementation(impl);
    render(<App />);
    const button = await copyButton();
    await click(button);
    expect(button.textContent).toBe("Copy failed");
    expect(document.querySelector("textarea")).toBeNull();
  });

  it("returns to Copy MD after 2.5 seconds", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("navigator", { clipboard: { writeText: vi.fn().mockResolvedValue(undefined) } });
    render(<App />);
    await act(() => vi.advanceTimersByTimeAsync(0));
    const button = screen.getByRole("button", { name: "Copy MD" });
    await click(button);
    expect(button.textContent).toBe("Copied");
    await act(() => vi.advanceTimersByTimeAsync(2_499));
    expect(button.textContent).toBe("Copied");
    await act(() => vi.advanceTimersByTimeAsync(1));
    expect(button.textContent).toBe("Copy MD");
  });

  it("copies the stale warning and the alerts of a degraded snapshot", async () => {
    fetchMock.mockResolvedValue(
      ok(
        snapshot({
          snapshot_stale: true,
          snapshot_age_seconds: 900,
          containers: [
            { name: "db", image: "db:1", state: "exited", status: "Exited (1)", health: "none" },
          ],
          backup: { ...snapshot().backup, status: "degraded" },
        })
      )
    );
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    render(<App />);
    await click(await copyButton());

    const md = writeText.mock.calls[0][0] as string;
    expect(md).toMatch(/^# Homelab health: \d+ alert\(s\)\n/);
    expect(md).toContain("Warning: telemetry snapshot is 900s old.");
    expect(md).toContain("## Alerts");
    expect(md).toContain("The last Restic backup run failed");
    expect(md).toContain("1 total, 0 running, 0 unhealthy, 1 needing attention");
  });
});

describe("degraded state rendering", () => {
  it("shows the stale banner with the snapshot age", async () => {
    fetchMock.mockResolvedValue(ok(snapshot({ snapshot_stale: true, snapshot_age_seconds: 600 })));
    render(<App />);
    expect(await screen.findByText(/Host telemetry snapshot is stale \(600s old\)/)).toBeTruthy();
    expect(screen.getByText("cockpit-collector.timer")).toBeTruthy();
  });

  it("says the snapshot is unreadable instead of 0s old", async () => {
    fetchMock.mockResolvedValue(ok(snapshot({ snapshot_stale: true, snapshot_age_seconds: 0 })));
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    render(<App />);
    expect(await screen.findByText(/No readable host telemetry snapshot\./)).toBeTruthy();
    expect(screen.queryByText(/0s old/)).toBeNull();
    await click(await copyButton());
    const md = writeText.mock.calls[0][0] as string;
    expect(md).toContain("Warning: no readable telemetry snapshot.");
    expect(md).not.toContain("0s old");
  });

  it("hides the stale banner for a fresh snapshot", async () => {
    render(<App />);
    await copyButton();
    expect(screen.queryByText(/Host telemetry snapshot is stale/)).toBeNull();
  });

  it("shows the error screen without data and recovers on Retry", async () => {
    fetchMock.mockResolvedValueOnce({ ok: false, status: 503, json: async () => ({}) });
    render(<App />);
    expect(await screen.findByText("Telemetry Unavailable")).toBeTruthy();
    expect(screen.getByText("HTTP 503")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Copy MD" })).toBeNull();

    await click(screen.getByRole("button", { name: /Retry/ }));
    expect(await copyButton()).toBeTruthy();
    expect(screen.queryByText("Telemetry Unavailable")).toBeNull();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("shows a network error message when fetch rejects", async () => {
    fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    render(<App />);
    expect(await screen.findByText("Telemetry Unavailable")).toBeTruthy();
    expect(screen.getByText("Failed to fetch")).toBeTruthy();
  });

  it("keeps the last snapshot and Copy MD when a later refresh fails", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    render(<App />);
    await copyButton();
    fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    await click(screen.getByRole("button", { name: /^Refresh/ }));

    expect(screen.queryByText("Telemetry Unavailable")).toBeNull();
    await click(await copyButton());
    expect(writeText.mock.calls[0][0]).toContain("# Homelab health: healthy");
  });

  it("labels unreachable AdGuard and SOC services", async () => {
    fetchMock.mockResolvedValue(
      ok(
        snapshot({
          adguard: { ...snapshot().adguard, reachable: false },
          soc: { ...snapshot().soc, reachable: false },
        })
      )
    );
    render(<App />);
    expect(await screen.findByText("Unconfigured")).toBeTruthy();
    expect(screen.getByText("Offline")).toBeTruthy();
  });

  it("renders an empty container list without crashing", async () => {
    fetchMock.mockResolvedValue(ok(snapshot({ containers: [] })));
    render(<App />);
    expect(await screen.findByText("No containers match the current search and filter.")).toBeTruthy();
  });
});
