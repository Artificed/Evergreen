import { formatLongDay } from "@/lib/format";
import type { CustomerSummary, Workflow } from "@/operator/queries";
import { planOf } from "@/plans/plans";

export const shortId = (id: string) => id.slice(0, 8);

export function describePlan({ banner, plan, status }: CustomerSummary): string {
  const { name } = planOf(plan);
  if (banner) {
    return `${name}, ${banner === "read_only" ? "read only" : "payment late"}`;
  }
  return status === "trialing" ? `${name}, trial` : name;
}

const NEXT_STEPS: Record<NonNullable<Workflow["next_step"]>, string> = {
  first_email: "Sends the first email",
  reminder: "Sends a reminder",
  read_only: "Sends the last email",
};

export function describeWorkflow({ due_at, next_step, status }: Workflow): string {
  if (status === "succeeded") {
    return "Finished";
  }
  if (status !== "running") {
    return "Stopped by an error";
  }
  const when = due_at ? ` on ${formatLongDay(due_at)}` : "";
  return next_step ? `${NEXT_STEPS[next_step]}${when}` : "Running";
}
