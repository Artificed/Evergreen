import { describe, expect, it } from "vitest";
import { explain, isMissing, isSignedOut, isTemporary, Problem } from "@/api/problem";

const problem = (status: number, code: string) =>
  new Problem(status, { type: `https://example.com/errors.md#${code}`, title: "A title" });

describe("a problem", () => {
  it("reads the format of the API", () => {
    const { code, message, requestId, status } = new Problem(409, {
      type: "https://example.com/errors.md#same-plan",
      title: "The customer already has this plan",
      request_id: "V2VbqhfKoAMEPcQ=",
    });
    expect({ code, message, requestId, status }).toEqual({
      code: "same-plan",
      message: "The customer already has this plan",
      requestId: "V2VbqhfKoAMEPcQ=",
      status: 409,
    });
  });

  it.each([
    [0, "offline"],
    [401, "login-needed"],
    [403, "blocked"],
    [404, "not-found"],
    [429, "too-many-requests"],
    [502, "server-error"],
  ])("knows what a %i from the firewall or API Gateway means", (status, code) => {
    expect(new Problem(status, { message: "Something" }).code).toBe(code);
    expect(new Problem(status, "<html>").code).toBe(code);
  });

  it("knows when trying again helps", () => {
    expect(isTemporary(problem(503, "billing-unavailable"))).toBe(true);
    expect(isTemporary(problem(409, "same-plan"))).toBe(false);
    expect(isTemporary(new Error("Something else"))).toBe(false);
  });

  it("knows when the login is over", () => {
    expect(isSignedOut(problem(410, "account-gone"))).toBe(true);
    expect(isSignedOut(problem(401, "session-over"))).toBe(true);
    expect(isSignedOut(problem(503, "billing-unavailable"))).toBe(false);
  });

  it("knows when a customer isn't there", () => {
    expect(isMissing(problem(404, "customer-not-found"))).toBe(true);
    expect(isMissing(problem(404, "not-found"))).toBe(false);
    expect(isMissing(null)).toBe(false);
  });

  it("explains what to do", () => {
    expect(explain(problem(409, "set-to-cancel"))).toContain("Undo the cancellation first");
    expect(explain(problem(503, "billing-unavailable"))).toContain("may have worked");
    expect(explain(new Problem(403, "<html>"))).toContain("The firewall blocked this.");
    expect(explain(problem(500, "server-error"))).toContain("Something went wrong on our side");
    expect(explain(new Error("Something else"))).toContain("Something went wrong on our side");
  });
});
