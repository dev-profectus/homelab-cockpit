import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import { isOverviewResponse, REQUEST_TIMEOUT_MS, requestJson, RequestTimeoutError } from "./apiFetch";

const hanging = () =>
  vi.fn(
    (_url: string, init?: RequestInit) =>
      new Promise((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () =>
          reject(new DOMException("aborted", "AbortError"))
        );
      })
  );

// A fetch that never settles, even when aborted (some proxies and polyfills behave so).
const deaf = () => vi.fn(() => new Promise(() => undefined));

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("requestJson", () => {
  it.each([
    ["honours abort", hanging],
    ["ignores abort", deaf],
  ])("rejects with RequestTimeoutError when the server %s", async (_name, make) => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", make());
    const pending = requestJson("/api/overview", {}, 1_000);
    const outcome = expect(pending).rejects.toBeInstanceOf(RequestTimeoutError);
    await vi.advanceTimersByTimeAsync(1_000);
    await outcome;
  });

  it("reads a body that is not JSON as null", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({ ok: true, status: 200, json: async () => JSON.parse("<html>") }))
    );
    await expect(requestJson("/x")).resolves.toEqual({ ok: true, status: 200, body: null });
  });

  it("stops when the caller aborts first", async () => {
    vi.stubGlobal("fetch", hanging());
    const parent = new AbortController();
    const pending = requestJson("/x", { signal: parent.signal });
    parent.abort();
    await expect(pending).rejects.toMatchObject({ name: "AbortError" });
  });
});

describe("isOverviewResponse", () => {
  it.each([null, [], "text", 42, {}, { host: {}, containers: "x", storage: [] }])(
    "rejects %j",
    (value) => {
      expect(isOverviewResponse(value)).toBe(false);
    }
  );
});

describe("App degraded states", () => {
  it("shows a timeout instead of loading forever when the API hangs", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", deaf());
    render(<App />);
    await act(() => vi.advanceTimersByTimeAsync(REQUEST_TIMEOUT_MS));
    expect(screen.getByText(/timed out after 15 s/i)).toBeTruthy();
  });

  it.each([null, [], { detail: "proxy says hi" }, "<html>"])(
    "shows an error, not a blank page, for an unexpected 200 body %j",
    async (body) => {
      vi.stubGlobal(
        "fetch",
        vi.fn(async () => ({ ok: true, status: 200, json: async () => body }))
      );
      render(<App />);
      expect(await screen.findByText(/Unexpected response from \/api\/overview/)).toBeTruthy();
    }
  );

  it("re-enables the wake button when the wake request hangs", async () => {
    vi.useFakeTimers();
    const overview = {
      mode: "demo",
      version: "1.4.0",
      generated_at: "2026-12-17T12:00:00Z",
      snapshot_age_seconds: 0,
      snapshot_stale: false,
      host: {
        hostname: "host.example",
        os_name: "Linux",
        uptime_human: "1d",
        cpu_percent: 1,
        ram_used_gb: 1,
        ram_total_gb: 8,
        cpu_temp_c: null,
        battery_percent: null,
        battery_limit_percent: null,
      },
      containers: [],
      storage: [],
      backup: { engine: "Restic", last_snapshot_at: null, status: "unknown", retention_policy: "", target: "" },
      adguard: { reachable: false, total_queries: 0, blocked_queries: 0, blocked_percent: 0, avg_processing_ms: 0 },
      soc: { reachable: false, service_version: null, active_cooldown_alerts: 0, monitored_sources: [] },
      gpu: { name: "GPU", state: "sleeping", loaded_models: [], wol_configured: true, auto_sleep_policy: "" },
      history: [],
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({ ok: true, status: 200, json: async () => overview })
      .mockImplementation(() => new Promise(() => undefined));
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);
    await act(() => vi.advanceTimersByTimeAsync(0));
    const wake = screen.getByRole("button", { name: /Wake GPU \(WoL\)/ });
    await act(async () => wake.click());
    expect(screen.getByText(/Broadcasting Magic Packet/)).toBeTruthy();
    await act(() => vi.advanceTimersByTimeAsync(REQUEST_TIMEOUT_MS));
    expect(screen.getByText(/timed out after 15 s/i)).toBeTruthy();
    expect(screen.getByRole("button", { name: /Wake GPU \(WoL\)/ })).toBeTruthy();
  });
});
