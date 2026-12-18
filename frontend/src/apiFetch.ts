import type { OverviewResponse } from "./types";

// The live overview probes AdGuard, the SIEM and the GPU worker with 1.5–2.5 s timeouts
// each; 15 s leaves room for all of them and still tells the user when the API hangs.
export const REQUEST_TIMEOUT_MS = 15_000;

export class RequestTimeoutError extends Error {
  constructor(timeoutMs: number) {
    super(`Request timed out after ${Math.round(timeoutMs / 1000)} s`);
    this.name = "RequestTimeoutError";
  }
}

export interface JsonResult {
  ok: boolean;
  status: number;
  body: unknown;
}

/**
 * fetch() plus JSON body under one deadline. The race also covers fetch implementations
 * (and proxies) that ignore the abort signal. A body that is not JSON reads as `null`.
 */
export async function requestJson(
  url: string,
  init: RequestInit = {},
  timeoutMs: number = REQUEST_TIMEOUT_MS
): Promise<JsonResult> {
  const controller = new AbortController();
  const parent = init.signal;
  const forwardAbort = () => controller.abort();
  if (parent?.aborted) controller.abort();
  parent?.addEventListener("abort", forwardAbort);
  let timer: ReturnType<typeof setTimeout> | undefined;
  const deadline = new Promise<never>((_, reject) => {
    timer = setTimeout(() => {
      controller.abort();
      reject(new RequestTimeoutError(timeoutMs));
    }, timeoutMs);
  });
  const request = (async () => {
    const res = await fetch(url, { ...init, signal: controller.signal });
    const body: unknown = await res.json().catch(() => null);
    return { ok: res.ok, status: res.status, body };
  })();
  try {
    return await Promise.race([request, deadline]);
  } finally {
    clearTimeout(timer);
    parent?.removeEventListener("abort", forwardAbort);
  }
}

const isObject = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

/** Minimal shape check so an odd 200 reply shows an error instead of a blank page. */
export function isOverviewResponse(value: unknown): value is OverviewResponse {
  if (!isObject(value)) return false;
  return (
    isObject(value.host) &&
    Array.isArray(value.containers) &&
    Array.isArray(value.storage) &&
    isObject(value.backup) &&
    isObject(value.adguard) &&
    isObject(value.soc) &&
    isObject(value.gpu)
  );
}
