import { cleanup, fireEvent, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  isEditableTarget,
  shortcutFor,
  useKeyboardShortcuts,
  type ShortcutHandlers,
} from "./useKeyboardShortcuts";

afterEach(() => {
  cleanup();
  document.body.innerHTML = "";
});

function keydown(init: KeyboardEventInit, target: EventTarget = document.body): KeyboardEvent {
  const event = new KeyboardEvent("keydown", { bubbles: true, cancelable: true, ...init });
  target.dispatchEvent(event);
  return event;
}

function mount(): { handlers: ShortcutHandlers; unmount: () => void } {
  const handlers = { refresh: vi.fn(), search: vi.fn(), export: vi.fn(), help: vi.fn() };
  const { unmount } = renderHook(() => useKeyboardShortcuts(handlers));
  return { handlers, unmount };
}

function element<K extends keyof HTMLElementTagNameMap>(tag: K): HTMLElementTagNameMap[K] {
  const el = document.createElement(tag);
  document.body.appendChild(el);
  return el;
}

describe("shortcutFor", () => {
  const event = (init: KeyboardEventInit, target?: EventTarget) => {
    const ev = new KeyboardEvent("keydown", init);
    if (target) Object.defineProperty(ev, "target", { value: target });
    return ev;
  };

  it.each([
    ["r", "refresh"],
    ["R", "refresh"],
    ["/", "search"],
    ["e", "export"],
    ["E", "export"],
    ["?", "help"],
  ] as const)("maps %s to %s", (key, action) => {
    expect(shortcutFor(event({ key }))).toBe(action);
  });

  it("allows Shift (needed for '/' on several keyboard layouts)", () => {
    expect(shortcutFor(event({ key: "/", shiftKey: true }))).toBe("search");
  });

  it.each([
    { key: "r", ctrlKey: true },
    { key: "r", metaKey: true },
    { key: "e", altKey: true },
    { key: "e", repeat: true },
    { key: "e", isComposing: true },
    { key: "x" },
    { key: "Enter" },
  ])("ignores %o", (init) => {
    expect(shortcutFor(event(init))).toBeNull();
  });
});

describe("isEditableTarget", () => {
  it("detects form fields and contenteditable elements", () => {
    expect(isEditableTarget(element("input"))).toBe(true);
    expect(isEditableTarget(element("textarea"))).toBe(true);
    expect(isEditableTarget(element("select"))).toBe(true);
    const editable = element("div");
    // jsdom does not compute isContentEditable; browsers do.
    Object.defineProperty(editable, "isContentEditable", { value: true });
    expect(isEditableTarget(editable)).toBe(true);
  });

  it("ignores non-editable targets", () => {
    expect(isEditableTarget(element("button"))).toBe(false);
    expect(isEditableTarget(element("div"))).toBe(false);
    expect(isEditableTarget(document.body)).toBe(false);
    expect(isEditableTarget(null)).toBe(false);
    expect(isEditableTarget(window)).toBe(false);
  });
});

describe("useKeyboardShortcuts", () => {
  it("calls the matching handler once per key press", () => {
    const { handlers } = mount();

    keydown({ key: "r" });
    keydown({ key: "/" });
    keydown({ key: "E" });

    expect(handlers.refresh).toHaveBeenCalledTimes(1);
    expect(handlers.search).toHaveBeenCalledTimes(1);
    expect(handlers.export).toHaveBeenCalledTimes(1);
  });

  it("prevents the default action of handled keys only", () => {
    mount();
    expect(keydown({ key: "/" }).defaultPrevented).toBe(true);
    expect(keydown({ key: "x" }).defaultPrevented).toBe(false);
    expect(keydown({ key: "r", ctrlKey: true }).defaultPrevented).toBe(false);
  });

  it.each(["input", "textarea", "select"] as const)("is ignored while typing in a %s", (tag) => {
    const { handlers } = mount();
    const field = element(tag);

    keydown({ key: "r" }, field);
    keydown({ key: "/" }, field);
    keydown({ key: "e" }, field);

    expect(handlers.refresh).not.toHaveBeenCalled();
    expect(handlers.search).not.toHaveBeenCalled();
    expect(handlers.export).not.toHaveBeenCalled();
  });

  it("works when focus is on a button", () => {
    const { handlers } = mount();
    keydown({ key: "r" }, element("button"));
    expect(handlers.refresh).toHaveBeenCalledTimes(1);
  });

  it("skips events another listener already handled", () => {
    const { handlers } = mount();
    const field = element("div");
    field.addEventListener("keydown", (e) => e.preventDefault());
    keydown({ key: "r" }, field);
    expect(handlers.refresh).not.toHaveBeenCalled();
  });

  it("uses the latest handlers after a re-render", () => {
    const first = vi.fn();
    const second = vi.fn();
    const { rerender } = renderHook(
      ({ refresh }) =>
        useKeyboardShortcuts({ refresh, search: vi.fn(), export: vi.fn(), help: vi.fn() }),
      { initialProps: { refresh: first } }
    );

    rerender({ refresh: second });
    fireEvent.keyDown(document.body, { key: "r" });

    expect(first).not.toHaveBeenCalled();
    expect(second).toHaveBeenCalledTimes(1);
  });

  it("removes the listener on unmount", () => {
    const { handlers, unmount } = mount();
    unmount();
    keydown({ key: "r" });
    expect(handlers.refresh).not.toHaveBeenCalled();
  });
});
