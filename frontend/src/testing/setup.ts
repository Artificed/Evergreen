import "@testing-library/jest-dom/vitest";
import { locks } from "node:worker_threads";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, vi } from "vitest";
import { isChatOpen } from "@/assistant/chat";
import { unmountAll } from "@/testing/mount";

class NoResizing implements ResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}

export const server = setupServer();
export const motion = { reduced: true };
export const device = { isSmall: false, isTouch: false };

function look(query: string) {
  if (query.includes("prefers-reduced-motion")) {
    return motion.reduced;
  }
  return query.includes("pointer") ? device.isTouch : device.isSmall;
}

const LETTER = 7;

vi.stubGlobal("ResizeObserver", NoResizing);
vi.stubGlobal("matchMedia", (query: string) =>
  Object.assign(new EventTarget(), { matches: look(query) }),
);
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
  isChatOpen.value = false;
  Object.assign(device, { isSmall: false, isTouch: false });
});
afterAll(() => server.close());
