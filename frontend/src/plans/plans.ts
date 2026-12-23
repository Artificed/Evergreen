import type { Schema } from "@/api/client";
import data from "@/plans/plans.json" with { type: "json" };

export type PlanName = Schema<"PlanName">;
export type PaidPlanName = Schema<"PaidPlanName">;
export type Feature = Schema<"Feature">;

export type Plan = {
  readonly id: PlanName;
  readonly name: string;
  readonly projects: number | null;
  readonly features: readonly Feature[];
  readonly monthly_cents: number;
  readonly seats_per_price: number;
};

export type PaidPlan = Plan & { readonly id: PaidPlanName };

export const TRIAL_DAYS = data.trial_days;
export const PLANS = data.plans as readonly Plan[];
export const PAID_PLANS = PLANS.filter((plan): plan is PaidPlan => plan.id !== "free");

export const FEATURE_NAMES: Record<Feature, string> = {
  analytics: "Analytics",
  export: "Export",
  api_access: "API access",
};
export const FEATURES = Object.keys(FEATURE_NAMES) as Feature[];

export const inSentence = (feature: Feature) =>
  feature === "api_access" ? "API access" : FEATURE_NAMES[feature].toLowerCase();

export function planOf(id: PlanName): Plan {
  const plan = PLANS.find((each) => each.id === id);
  if (!plan) {
    throw new Error(`There is no plan called ${id}`);
  }
  return plan;
}

export const FREE = planOf("free");

export const monthlyPrice = (plan: Plan, seats: number | null) =>
  plan.monthly_cents * Math.ceil((seats ?? 1) / plan.seats_per_price);

export function nameWithSeats(id: PlanName, seats: number | null): string {
  const { name, seats_per_price } = planOf(id);
  return seats_per_price > 1 && seats ? `${name} with ${seats} seats` : name;
}

export const formatProjects = (projects: number | null) => projects?.toString() ?? "Unlimited";
