import "@testing-library/jest-dom/vitest";
import { afterEach, vi } from "vitest";
import { cleanup } from "@testing-library/react";

// Node 26 defines a stub `localStorage` global (undefined without --localstorage-file)
// that can shadow jsdom's implementation. Install a small in-memory Storage when missing.
function makeStorage(): Storage {
  const store = new Map<string, string>();
  return {
    get length() {
      return store.size;
    },
    clear: () => store.clear(),
    getItem: (k: string) => (store.has(k) ? store.get(k)! : null),
    key: (i: number) => Array.from(store.keys())[i] ?? null,
    removeItem: (k: string) => {
      store.delete(k);
    },
    setItem: (k: string, v: string) => {
      store.set(k, String(v));
    },
  };
}

if (typeof globalThis.localStorage === "undefined" || globalThis.localStorage === null) {
  const storage = makeStorage();
  Object.defineProperty(globalThis, "localStorage", { value: storage, configurable: true, writable: true });
  if (typeof window !== "undefined") {
    Object.defineProperty(window, "localStorage", { value: storage, configurable: true, writable: true });
  }
}

// jsdom does not implement scrollIntoView
if (typeof Element !== "undefined" && !Element.prototype.scrollIntoView) {
  Element.prototype.scrollIntoView = function scrollIntoView() {
    /* no-op in tests */
  };
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  try {
    globalThis.localStorage?.clear();
  } catch {
    // ignore
  }
});

// jsdom does not implement scrolling; the router scrolls to top on navigation.
if (!window.scrollTo || String(window.scrollTo).includes("not implemented")) {
  window.scrollTo = (() => undefined) as typeof window.scrollTo;
}
