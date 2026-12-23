import { describe, expect, it } from "vitest";
import {
  formatProjects,
  inSentence,
  monthlyPrice,
  nameWithSeats,
  type PlanName,
  planOf,
} from "@/plans/plans";

describe("plans", () => {
  it.each([
    ["free", null, 0],
    ["pro", 1, 1000],
    ["team", 5, 3000],
    ["team", 6, 6000],
    ["team", 10, 6000],
  ] as const)("%s with %s seats costs %i cents a month", (plan, seats, cents) => {
    expect(monthlyPrice(planOf(plan), seats)).toBe(cents);
  });

  it("only names the seats of a plan that has them", () => {
    expect(nameWithSeats("pro", 1)).toBe("Pro");
    expect(nameWithSeats("team", 10)).toBe("Team with 10 seats");
    expect(nameWithSeats("team", null)).toBe("Team");
  });

  it("writes features and projects in words", () => {
    expect(inSentence("export")).toBe("export");
    expect(inSentence("api_access")).toBe("API access");
    expect(formatProjects(3)).toBe("3");
    expect(formatProjects(null)).toBe("Unlimited");
  });

  it("refuses a plan that doesn't exist", () => {
    expect(() => planOf("gold" as PlanName)).toThrow("There is no plan called gold");
  });
});
