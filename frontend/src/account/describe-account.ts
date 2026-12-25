import { type Summary, stateOf } from "@/account/account-state";
import type { Me } from "@/api/queries";
import { formatDay, formatLongDay, formatMoney } from "@/lib/format";
import { monthlyPrice, nameWithSeats, planOf } from "@/plans/plans";

type Words = Pick<Summary, "text" | "title">;
type Description = Pick<Summary, "tone"> & { customer: Words; operator: Words };

function describeNextPayment(me: Me, credit: string): string {
  if (!me.next_payment_at) {
    return "";
  }
  const day = formatLongDay(me.next_payment_at);
  if (me.credit <= 0) {
    return ` The next payment is on ${day}.`;
  }
  return me.next_payment_amount
    ? ` ${credit} lowers the next payment on ${day} to ${formatMoney(me.next_payment_amount)}.`
    : ` ${credit} covers the next payment on ${day}.`;
}

function describeState(me: Me): Description {
  const state = stateOf(me);
  const plan = planOf(me.plan);
  const price = formatMoney(monthlyPrice(plan, me.seats));
  const credit = `credit of ${formatMoney(me.credit)}`;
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
    case "ended": {
      const left = me.credit > 0 ? ` A ${credit} is left for the next plan.` : "";
      return {
        tone: "quiet",
        customer: {
          title: "Your plan has ended",
          text: `You're on Free now, and you keep every project.${left}`,
        },
        operator: {
          title: "The plan has ended",
          text: `This customer is on the Free plan now and keeps every project.${left}`,
        },
      };
    }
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
      return {
        tone: "good",
        customer: {
          title: `You're on ${name}`,
          text: `It costs ${price} a month.${describeNextPayment(me, `Your ${credit}`)}`,
        },
        operator: {
          title: `On ${name}`,
          text: `This customer pays ${price} a month.${describeNextPayment(me, `The ${credit}`)}`,
        },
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
