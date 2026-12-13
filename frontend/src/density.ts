import { useCallback, useState } from "react";

export const DENSITY_STORAGE_KEY = "cockpit_density";

export type Density = "comfortable" | "compact";

/** Stored choice; comfortable when storage is blocked or holds something unexpected. */
export function loadDensity(): Density {
  try {
    return window.localStorage.getItem(DENSITY_STORAGE_KEY) === "compact" ? "compact" : "comfortable";
  } catch {
    return "comfortable";
  }
}

export function useDensity() {
  const [density, setDensity] = useState<Density>(loadDensity);

  const toggle = useCallback(() => {
    const next: Density = density === "compact" ? "comfortable" : "compact";
    setDensity(next);
    try {
      window.localStorage.setItem(DENSITY_STORAGE_KEY, next);
    } catch {
      // Private mode or quota: the choice still applies to this page.
    }
  }, [density]);

  return { density, toggle };
}
