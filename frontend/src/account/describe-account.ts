import { type Summary, stateOf } from "@/account/account-state";
import type { Me } from "@/api/queries";
import { formatDay, formatLongDay, formatMoney } from "@/lib/format";
import { monthlyPrice, nameWithSeats, planOf } from "@/plans/plans";

type Words = Pick<Summary, "text" | "title">;
type Description = Pick<Summary, "tone"> & { customer: Words; operator: Words };

function describeState(me: Me): Description {
  const state = stateOf(me);
  const plan = planOf(me.plan);
  const price = formatMoney(monthlyPrice(plan, me.seats));
  switch (state.kind) {
    case "new":
      return {
        tone: "quiet",
        customer: {
          title: "You're on the Free plan",
          text: "Start a paid plan to see what billing does.",
        },
        operator: {
          title: "On the Free plan",
          text: "This customer never had another plan.",
        },
      };
    case "first_payment_failed":
      return {
        tone: "bad",
        customer: {
          title: "Your first payment didn't go through",
          text: "You're still on Free. Choose the plan again to try another card.",
        },
        operator: {
          title: "The first payment didn't go through",
          text: "This customer is still on the Free plan.",
        },
      };
    case "ended":
      return {
        tone: "quiet",
        customer: {
          title: "Your plan has ended",
          text: "You're on Free now, and you keep every project.",
        },
        operator: {
          title: "The plan has ended",
          text: "This customer is on the Free plan now and keeps every project.",
        },
      };
    case "read_only": {
      const text = `The payment is more than 7 days late. ${plan.name} comes back as soon as it's paid.`;
      return {
        tone: "bad",
        customer: { title: "Your account is read only", text },
        operator: { title: "The account is read only", text },
      };
    }
    case "late": {
      const until = formatLongDay(state.until);
      return {
        tone: "bad",
        customer: {
          title: "Your payment failed",
          text: `You keep everything in ${plan.name} until ${until}. If your card isn't fixed by then, you can still see everything but not change it.`,
        },
        operator: {
          title: "The payment failed",
          text: `This customer keeps everything in ${plan.name} until ${until}.`,
        },
      };
    }
    case "ending": {
      const ends = `${plan.name} ${state.trial ? "trial" : "plan"} ends on ${formatDay(state.on)}`;
      const due = me.next_payment_at ? " This month is still billed." : "";
      return {
        tone: "quiet",
        customer: {
          title: `Your ${ends}`,
          text: `You keep everything until then and move to Free after that.${due}`,
        },
        operator: {
          title: `The ${ends}`,
          text: `This customer keeps everything until then and moves to Free after that.${due}`,
        },
      };
    }
    case "trial": {
      const until = formatDay(state.until);
      return {
        tone: "good",
        customer: {
          title: `You're trying ${plan.name} until ${until}`,
          text: `After that it costs ${price} a month, unless you cancel before.`,
        },
        operator: {
          title: `Trying ${plan.name} until ${until}`,
          text: `After that this customer pays ${price} a month.`,
        },
      };
    }
    case "active": {
      const name = nameWithSeats(me.plan, me.seats);
      const next = me.next_payment_at
        ? ` The next payment is on ${formatLongDay(me.next_payment_at)}.`
        : "";
      return {
        tone: "good",
        customer: { title: `You're on ${name}`, text: `It costs ${price} a month.${next}` },
        operator: { title: `On ${name}`, text: `This customer pays ${price} a month.${next}` },
      };
    }
  }
}

export function describeAccount(me: Me): Summary {
  const { customer, tone } = describeState(me);
  return { tone, ...customer };
}

export function describeCustomer(me: Me): Summary {
  const { operator, tone } = describeState(me);
  return { tone, ...operator };
}

function whatComesFirst(me: Me, text: string): string {
  if (me.banner) {
    return "Fix your card before you change your plan.";
  }
  return me.ends_at ? "Undo the cancellation first, then you can change it." : text;
}

export function describePlanPage(me: Me): Summary {
  const { text, title } = describeAccount(me);
  return { tone: "good", title: "Change plan", text: `${title}. ${whatComesFirst(me, text)}` };
}
