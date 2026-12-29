import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import type { ContainerInfo, OverviewResponse } from "./types";

const container = (name: string, image: string, state: string, health: string): ContainerInfo => ({
  name,
  image,
  state,
  status: state === "running" ? "Up 3 days" : "Exited (137) 2 hours ago",
  health,
});

const OVERVIEW: OverviewResponse = {
  mode: "demo",
  version: "1.2.0",
  generated_at: "2026-12-01T23:00:00Z",
  snapshot_age_seconds: 10,
  snapshot_stale: false,
  host: {
    hostname: "homelab-test",
    os_name: "Ubuntu 26.04.1 LTS",
    uptime_human: "1d 02h",
    cpu_percent: 10,
    ram_used_gb: 4,
    ram_total_gb: 16,
    cpu_temp_c: null,
    battery_percent: null,
    battery_limit_percent: null,
  },
  containers: [
    container("caddy", "caddy:2", "running", "healthy"),
    container("vaultwarden", "vaultwarden/server:1.33.2", "running", "unhealthy"),
    container("jellyfin", "jellyfin/jellyfin:10.10", "exited", "none"),
    container("adguardhome", "adguard/adguardhome:v0.107", "running", "none"),
  ],
  storage: [],
  backup: {
    engine: "Restic + Rclone (AES-256)",
    last_snapshot_at: null,
    status: "healthy",
    retention_policy: "14d / 4w / 6m",
    target: "Encrypted Offsite Cloud",
  },
  adguard: {
    reachable: true,
    total_queries: 100,
    blocked_queries: 10,
    blocked_percent: 10,
    avg_processing_ms: 3,
  },
  soc: {
    reachable: true,
    service_version: "1.2.0",
    active_cooldown_alerts: 0,
    monitored_sources: ["/var/log/auth.log"],
  },
  gpu: {
    name: "GPU Worker",
    state: "sleeping",
    loaded_models: [],
    wol_configured: false,
    auto_sleep_policy: "S3 Sleep after 10 min idle",
  },
  history: [],
};

let fetchMock: ReturnType<typeof vi.fn>;

beforeEach(() => {
  fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => OVERVIEW });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

async function renderDashboard() {
  render(<App />);
  await waitFor(() => expect(screen.getByText("Homelab Cockpit")).toBeTruthy());
}

const tableNames = () =>
  screen
    .getAllByRole("row")
    .slice(1)
    .map((row) => within(row).getAllByRole("cell")[0].textContent);

const pill = (name: RegExp) =>
  within(screen.getByRole("group", { name: /Filter containers by status/i })).getByRole(
    "button",
    { name }
  );

// jsdom's Blob has no text(); read it through FileReader instead.
function readBlob(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(reader.error);
    reader.readAsText(blob);
  });
}

const overviewCalls = () => fetchMock.mock.calls.filter(([url]) => url === "/api/overview").length;

describe("container search and status pills", () => {
  it("shows per-status counts and filters the table", async () => {
    await renderDashboard();

    expect(pill(/^All/).textContent).toBe("All4");
    expect(pill(/^Running/).textContent).toBe("Running3");
    expect(pill(/Unhealthy/).textContent).toBe("Unhealthy / Stopped2");
    expect(pill(/^All/).getAttribute("aria-pressed")).toBe("true");
    expect(tableNames()).toEqual(["adguardhome", "caddy", "jellyfin", "vaultwarden"]);

    fireEvent.click(pill(/Unhealthy/));
    expect(pill(/Unhealthy/).getAttribute("aria-pressed")).toBe("true");
    expect(tableNames()).toEqual(["jellyfin", "vaultwarden"]);

    fireEvent.click(pill(/^Running/));
    expect(tableNames()).toEqual(["adguardhome", "caddy", "vaultwarden"]);
  });

  it("combines search with the active pill and updates counts", async () => {
    await renderDashboard();
    const search = screen.getByRole("searchbox", { name: /Search containers/i });

    fireEvent.change(search, { target: { value: "ADGUARD/" } });
    expect(tableNames()).toEqual(["adguardhome"]);
    expect(pill(/^All/).textContent).toBe("All1");
    expect(pill(/Unhealthy/).textContent).toBe("Unhealthy / Stopped0");

    fireEvent.click(pill(/Unhealthy/));
    expect(screen.getByText(/No containers match the current search and filter/i)).toBeTruthy();

    fireEvent.change(search, { target: { value: "" } });
    expect(tableNames()).toEqual(["jellyfin", "vaultwarden"]);
  });
});

describe("keyboard shortcuts", () => {
  it("R refreshes telemetry, but not while typing in the search box", async () => {
    await renderDashboard();
    const initial = overviewCalls();

    fireEvent.keyDown(document.body, { key: "r" });
    await waitFor(() => expect(overviewCalls()).toBe(initial + 1));

    const search = screen.getByRole("searchbox", { name: /Search containers/i });
    fireEvent.keyDown(search, { key: "r" });
    fireEvent.keyDown(search, { key: "e" });
    expect(overviewCalls()).toBe(initial + 1);
  });

  it("/ focuses the container search without typing a slash", async () => {
    await renderDashboard();
    const search = screen.getByRole("searchbox", { name: /Search containers/i });
    expect(document.activeElement).not.toBe(search);

    const notCancelled = fireEvent.keyDown(document.body, { key: "/" });

    expect(document.activeElement).toBe(search);
    expect(notCancelled).toBe(false);
    expect((search as HTMLInputElement).value).toBe("");
  });

  it("E exports the current snapshot as JSON", async () => {
    // Restored by vi.restoreAllMocks() in afterEach.
    const createObjectURL = vi
      .spyOn(URL, "createObjectURL")
      .mockImplementation((_blob: Blob | MediaSource) => "blob:snapshot");
    const revokeObjectURL = vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    await renderDashboard();

    fireEvent.keyDown(document.body, { key: "E" });

    expect(click).toHaveBeenCalledTimes(1);
    const anchor = click.mock.contexts[0] as HTMLAnchorElement;
    expect(anchor.download).toBe("homelab-cockpit-demo-snapshot.json");
    const blob = createObjectURL.mock.calls[0][0] as Blob;
    expect(blob.type).toBe("application/json");
    expect(JSON.parse(await readBlob(blob))).toEqual(OVERVIEW);
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:snapshot");
  });

  it("E works from the moment the dashboard is on screen", async () => {
    vi.spyOn(URL, "createObjectURL").mockImplementation(() => "blob:snapshot");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    // An observer runs right after React changes the page, before its passive effects.
    const observer = new MutationObserver(() => {
      if (!screen.queryByText("Homelab Cockpit")) return;
      observer.disconnect();
      fireEvent.keyDown(document.body, { key: "e" });
    });
    observer.observe(document.body, { childList: true, subtree: true });

    render(<App />);

    await waitFor(() => expect(click).toHaveBeenCalledTimes(1));
  });

  it("ignores shortcuts combined with Ctrl / Cmd", async () => {
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    await renderDashboard();
    const initial = overviewCalls();

    fireEvent.keyDown(document.body, { key: "r", ctrlKey: true });
    fireEvent.keyDown(document.body, { key: "e", metaKey: true });

    expect(overviewCalls()).toBe(initial);
    expect(click).not.toHaveBeenCalled();
  });

  it("advertises the shortcuts on the controls", async () => {
    await renderDashboard();
    expect(screen.getByRole("button", { name: /Refresh/ }).getAttribute("aria-keyshortcuts")).toBe(
      "R"
    );
    expect(
      screen.getByRole("button", { name: /Export JSON/ }).getAttribute("aria-keyshortcuts")
    ).toBe("E");
    expect(
      screen.getByRole("searchbox", { name: /Search containers/i }).getAttribute("aria-keyshortcuts")
    ).toBe("/");
  });
});
