import { useCallback, useState } from "react";

export const REFRESH_STORAGE_KEY = "cockpit_refresh_interval";

export const REFRESH_OPTIONS = [
  { value: "15", label: "15s", ms: 15_000 },
  { value: "30", label: "30s", ms: 30_000 },
  { value: "60", label: "60s", ms: 60_000 },
  { value: "paused", label: "Paused", ms: null },
] as const;

export type RefreshValue = (typeof REFRESH_OPTIONS)[number]["value"];

export const DEFAULT_REFRESH: RefreshValue = "15";

const isRefreshValue = (value: unknown): value is RefreshValue =>
  REFRESH_OPTIONS.some((option) => option.value === value);

/** Stored choice, or the default when storage is blocked or holds something unexpected. */
export function loadRefresh(): RefreshValue {
  try {
    const stored = window.localStorage.getItem(REFRESH_STORAGE_KEY);
    return isRefreshValue(stored) ? stored : DEFAULT_REFRESH;
  } catch {
    return DEFAULT_REFRESH;
  }
}

export function useRefreshInterval() {
  const [value, setValue] = useState<RefreshValue>(loadRefresh);

  const select = useCallback((next: string) => {
    if (!isRefreshValue(next)) return;
    setValue(next);
    try {
      window.localStorage.setItem(REFRESH_STORAGE_KEY, next);
    } catch {
      // Private mode or quota: the choice still applies to this page.
    }
  }, []);

  const intervalMs = REFRESH_OPTIONS.find((option) => option.value === value)?.ms ?? null;
  return { value, intervalMs, select };
}
