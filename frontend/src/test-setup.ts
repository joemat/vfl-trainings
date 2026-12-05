import "@testing-library/jest-dom/vitest";

// Newer Node versions shadow jsdom's Storage; an in-memory stub keeps tests deterministic.
for (const name of ["localStorage", "sessionStorage"] as const) {
  if (typeof window[name]?.getItem !== "function") {
    const store = new Map<string, string>();
    Object.defineProperty(window, name, {
      configurable: true,
      value: {
        get length() { return store.size; },
        clear: () => store.clear(),
        getItem: (k: string) => store.get(k) ?? null,
        setItem: (k: string, v: string) => void store.set(k, String(v)),
        removeItem: (k: string) => void store.delete(k),
        key: (i: number) => [...store.keys()][i] ?? null,
      },
    });
  }
}
