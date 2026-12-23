import { type AccountState, type Summary, stateOf, TONES } from "@/account/account-state";
import type { Me } from "@/api/queries";
import { formatDay, formatLongDay, formatMoney } from "@/lib/format";
import { monthlyPrice, nameWithSeats, planOf } from "@/plans/plans";

type Words = Omit<Summary, "tone">;

export const priceOf = ({ plan, seats }: Me) => formatMoney(monthlyPrice(planOf(plan), seats));

export const nextPaymentOf = ({ next_payment_at }: Me) =>
  next_payment_at ? ` The next payment is on ${formatLongDay(next_payment_at)}.` : "";

function tell(me: Me, state: AccountState): Words {
  const { name } = planOf(me.plan);
  switch (state.kind) {
    case "new":
      return {
        title: "You're on the Free plan",
        text: "Pick a plan and pay with a test card to see what billing does. No real money is involved.",
      };
    case "first_payment_failed":
      return {
        title: "Your first payment didn't go through",
        text: "You're still on Free. Pick a plan again to try another card.",
      };
    case "ended":
      return {
        title: "Your plan has ended",
        text: "You're on Free now. Nothing was deleted, and you can pick a plan again at any time.",
      };
    case "read_only":
      return {
        title: "Your account is read only",
        text: `The payment is more than 7 days late. You can still see everything, and ${name} comes back as soon as it's paid.`,
      };
    case "late":
      return {
        title: "Your payment failed",
        text: `You keep everything in ${name} until ${formatLongDay(state.until)}. If your card isn't fixed by then, you can still see everything but not change it.`,
      };
    case "ending":
      return {
        title: `Your ${name} ${state.trial ? "trial" : "plan"} ends on ${formatDay(state.on)}`,
        text: "You keep everything until then and move to Free after it. No more payments are taken.",
      };
    case "trial":
      return {
        title: `You're trying ${name} until ${formatDay(state.until)}`,
        text: `After that it costs ${priceOf(me)} a month, unless you cancel before.`,
      };
    case "active":
      return {
        title: `You're on ${nameWithSeats(me.plan, me.seats)}`,
        text: `It costs ${priceOf(me)} a month.${nextPaymentOf(me)}`,
      };
  }
}

export function describeAccount(me: Me): Summary {
  const state = stateOf(me);
  return { tone: TONES[state.kind], ...tell(me, state) };
}

function whatComesFirst(me: Me, text: string): string {
  if (me.banner) {
    return "Fix your card first. After the payment you can change your plan.";
  }
  return me.ends_at ? "Keep it first, then you can change it." : text;
}

export function describePlanPage(me: Me): Summary {
  const { text, title } = describeAccount(me);
  return { tone: "good", title: "Change plan", text: `${title}. ${whatComesFirst(me, text)}` };
}
