import "@testing-library/jest-dom/vitest";

// recharts measures its container; jsdom has no layout, so give it a stub.
class RO {
  observe() {}
  unobserve() {}
  disconnect() {}
}
(globalThis as unknown as { ResizeObserver: typeof RO }).ResizeObserver = RO;
