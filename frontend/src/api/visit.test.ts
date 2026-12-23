import { expect, it, vi } from "vitest";
import { demoVisit } from "@/api/visit";
import { TODAY, TOMORROW } from "@/testing/fixtures";

it("remembers a demo until it ends", () => {
  expect(demoVisit.ends()).toBeNull();
  demoVisit.remember(TOMORROW);
  expect(demoVisit.ends()).toEqual(new Date(TOMORROW));
  vi.setSystemTime(new Date(Date.parse(TOMORROW) + 1));
  expect(demoVisit.ends()).toBeNull();
  vi.setSystemTime(TODAY);
  expect(demoVisit.ends()).not.toBeNull();
  demoVisit.forget();
  expect(demoVisit.ends()).toBeNull();
  vi.useRealTimers();
});

it("works in a browser that blocks storage", () => {
  const blocked = vi.spyOn(window, "localStorage", "get").mockImplementation(() => {
    throw new DOMException("The operation is insecure", "SecurityError");
  });
  demoVisit.remember(TOMORROW);
  demoVisit.forget();
  expect(demoVisit.ends()).toBeNull();
  blocked.mockRestore();
});
