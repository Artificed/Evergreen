import { type AccountState, type Summary, stateOf, TONES } from "@/account/account-state";
import { nextPaymentOf, priceOf } from "@/account/describe-account";
import type { Me } from "@/api/queries";
import { formatDay, formatLongDay } from "@/lib/format";
import type { CustomerSummary, Workflow } from "@/operator/queries";
import { nameWithSeats, planOf } from "@/plans/plans";

export const shortId = (id: string) => id.slice(0, 8);

function tell(me: Me, state: AccountState): Omit<Summary, "tone"> {
  const { name } = planOf(me.plan);
  switch (state.kind) {
    case "new":
      return { title: "On the Free plan", text: "This customer never had another plan." };
    case "first_payment_failed":
      return {
        title: "The first payment didn't go through",
        text: "This customer is still on the Free plan.",
      };
    case "ended":
      return {
        title: "The plan has ended",
        text: "This customer is on the Free plan now, and nothing was deleted.",
      };
    case "read_only":
      return {
        title: "The account is read only",
        text: `The payment is more than 7 days late. ${name} comes back as soon as it's paid.`,
      };
    case "late":
      return {
        title: "The payment failed",
        text: `This customer keeps everything in ${name} until ${formatLongDay(state.until)}.`,
      };
    case "ending":
      return {
        title: `The ${name} ${state.trial ? "trial" : "plan"} ends on ${formatDay(state.on)}`,
        text: "This customer keeps everything until then and moves to Free after it.",
      };
    case "trial":
      return {
        title: `Trying ${name} until ${formatDay(state.until)}`,
        text: `After that this customer pays ${priceOf(me)} a month.`,
      };
    case "active":
      return {
        title: `On ${nameWithSeats(me.plan, me.seats)}`,
        text: `This customer pays ${priceOf(me)} a month.${nextPaymentOf(me)}`,
      };
  }
}

export function describeCustomer(me: Me): Summary {
  const state = stateOf(me);
  return { tone: TONES[state.kind], ...tell(me, state) };
}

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
