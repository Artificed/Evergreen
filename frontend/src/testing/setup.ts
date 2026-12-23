import "@testing-library/jest-dom/vitest";
import { locks } from "node:worker_threads";
import { afterAll, afterEach, beforeAll, vi } from "vitest";
import { unmountAll } from "@/testing/mount";
import { server } from "@/testing/server";

class NoResizing implements ResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}

export const motion = { reduced: true };

const LETTER = 7;

vi.stubGlobal("ResizeObserver", NoResizing);
vi.stubGlobal("matchMedia", () => ({ matches: motion.reduced }));
vi.stubGlobal("scrollTo", vi.fn());
Element.prototype.scrollIntoView = vi.fn();
Object.defineProperty(navigator, "locks", { value: locks });
Object.defineProperty(document, "fonts", { value: new EventTarget() });
Object.defineProperty(HTMLCanvasElement.prototype, "getContext", {
  value: () => ({ measureText: (text: string) => ({ width: text.length * LETTER }) }),
});

beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
afterEach(() => {
  unmountAll();
  server.resetHandlers();
  localStorage.clear();
  sessionStorage.clear();
});
afterAll(() => server.close());
