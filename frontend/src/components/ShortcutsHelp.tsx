import { X } from "lucide-react";
import { useEffect, useRef } from "react";
import { SHORTCUT_KEYS } from "../useKeyboardShortcuts";

const SHORTCUTS: readonly [string, string][] = [
  [SHORTCUT_KEYS.refresh, "Refresh telemetry"],
  [SHORTCUT_KEYS.search, "Search containers"],
  [SHORTCUT_KEYS.export, "Export JSON snapshot"],
  [SHORTCUT_KEYS.help, "Show this help"],
  ["Esc", "Close this help"],
];

/** Modal list of the keyboard shortcuts; closed by Esc, the close button or a click outside. */
export function ShortcutsHelp({ onClose }: { onClose: () => void }) {
  const closeRef = useRef<HTMLButtonElement | null>(null);
  const latestClose = useRef(onClose);
  useEffect(() => {
    latestClose.current = onClose;
  });

  useEffect(() => {
    const previous = document.activeElement;
    closeRef.current?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") latestClose.current();
      // The close button is the only control, so Tab must not leave the dialog.
      else if (event.key === "Tab") closeRef.current?.focus();
      else return;
      event.preventDefault();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      if (previous instanceof HTMLElement) previous.focus();
    };
  }, []);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/70 p-4"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="shortcuts-help-title"
        className="w-full max-w-xs rounded-2xl border border-slate-700 bg-slate-900 p-4 shadow-xl"
      >
        <div className="flex items-center justify-between">
          <h2 id="shortcuts-help-title" className="text-sm font-semibold text-white">
            Keyboard shortcuts
          </h2>
          <button
            ref={closeRef}
            onClick={onClose}
            aria-label="Close keyboard shortcuts"
            className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-200"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <dl className="mt-3 space-y-2 text-xs">
          {SHORTCUTS.map(([key, description]) => (
            <div key={key} className="flex items-center justify-between gap-4">
              <dt className="text-slate-300">{description}</dt>
              <dd>
                <kbd className="rounded border border-slate-700 bg-slate-950 px-1.5 font-mono leading-5 text-slate-300">
                  {key}
                </kbd>
              </dd>
            </div>
          ))}
        </dl>
      </div>
    </div>
  );
}
