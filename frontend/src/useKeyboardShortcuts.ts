import { useEffect, useLayoutEffect, useRef } from "react";

export type ShortcutAction = "refresh" | "search" | "export" | "help";

export interface ShortcutHandlers {
  refresh: () => void;
  search: () => void;
  export: () => void;
  help: () => void;
}

/** Keys shown in the UI hints; matching is case-insensitive for letters. */
export const SHORTCUT_KEYS: Record<ShortcutAction, string> = {
  refresh: "R",
  search: "/",
  export: "E",
  help: "?",
};

/** True when typing in this element should never trigger a global shortcut. */
export function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable) return true;
  const tag = target.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
}

/** Map a keydown event to a dashboard action, or null when it is not a plain shortcut. */
export function shortcutFor(event: KeyboardEvent): ShortcutAction | null {
  // Shift stays allowed: "/" needs Shift on several layouts (e.g. PT, DE).
  if (event.ctrlKey || event.metaKey || event.altKey || event.isComposing || event.repeat) {
    return null;
  }
  if (isEditableTarget(event.target)) return null;
  switch (event.key.toLowerCase()) {
    case "r":
      return "refresh";
    case "/":
      return "search";
    case "e":
      return "export";
    case "?":
      return "help";
    default:
      return null;
  }
}

/** Global R / "/" / E / "?" shortcuts; ignored while the user types in form fields. */
export function useKeyboardShortcuts(handlers: ShortcutHandlers): void {
  const latest = useRef(handlers);
  // Before the browser can deliver a key to the new screen: a passive effect may run after it.
  useLayoutEffect(() => {
    latest.current = handlers;
  });

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.defaultPrevented) return;
      const action = shortcutFor(event);
      if (!action) return;
      // Keep "/" from being typed into the search box it focuses (and Firefox quick find).
      event.preventDefault();
      latest.current[action]();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);
}
