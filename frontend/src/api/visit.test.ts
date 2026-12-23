import { expect, it, vi } from "vitest";
import { demoVisit, operatorVisit, placeBefore, rememberPlace } from "@/api/visit";
import { TODAY, TOMORROW } from "@/testing/fixtures";

it("remembers a demo until it ends", () => {
  expect(demoVisit.ends()).toBeNull();
  demoVisit.remember(TOMORROW);
  expect(demoVisit.ends()).toEqual(new Date(TOMORROW));
  expect(operatorVisit.ends()).toBeNull();
  vi.setSystemTime(new Date(Date.parse(TOMORROW) + 1));
  expect(demoVisit.ends()).toBeNull();
  vi.setSystemTime(TODAY);
  expect(demoVisit.ends()).not.toBeNull();
  demoVisit.forget();
  expect(demoVisit.ends()).toBeNull();
  vi.useRealTimers();
});

it("remembers where a login started", () => {
  expect(placeBefore()).toBe("/operator");
  rememberPlace("/operator/customers/cus-1");
  expect(placeBefore()).toBe("/operator/customers/cus-1");
});

it("works in a browser that blocks storage", () => {
  const blocked = (["localStorage", "sessionStorage"] as const).map((name) =>
    vi.spyOn(window, name, "get").mockImplementation(() => {
      throw new DOMException("The operation is insecure", "SecurityError");
    }),
  );
  demoVisit.remember(TOMORROW);
  demoVisit.forget();
  rememberPlace("/operator/customers/cus-1");
  expect(demoVisit.ends()).toBeNull();
  expect(placeBefore()).toBe("/operator");
  for (const storage of blocked) {
    storage.mockRestore();
  }
});
