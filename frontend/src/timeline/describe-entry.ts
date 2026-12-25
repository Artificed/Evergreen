import type { Tone } from "@/account/account-state";
import { isPaidByCredit } from "@/account/describe-invoice";
import type { Schema } from "@/api/client";
import type { TimelineEntry } from "@/api/queries";
import { formatDay, formatList, formatMoney } from "@/lib/format";
import { FEATURE_NAMES, type Feature, formatProjects, nameWithSeats, planOf } from "@/plans/plans";
import { OWN_STEPS } from "@/timeline/own-steps";

type State = Schema<"CustomerState">;
type Subscription = Schema<"SubscriptionState">;
type Access = Schema<"AccessState">;
type Invoice = Schema<"ChangedInvoice">;

export type Description = {
  tone: Tone;
  title: string;
  label: string | null;
  text?: string;
  at?: string | null | undefined;
  hasEmail?: boolean;
};
export type EntrySummary = Omit<Description, "at"> & { at: string; changes: string[] };

const LIVE = new Set(["active", "past_due", "trialing"]);

const CORRECTED: Description = {
  tone: "quiet",
  title: "A comparison with Stripe fixed the account",
  label: "Fixed",
};

const isLive = (subscription: Subscription | null): subscription is Subscription =>
  subscription !== null && LIVE.has(subscription.status);

const isPaid = ({ status, amount_paid }: Invoice) => status === "paid" && amount_paid > 0;

const isUsedUpCredit = (invoice: Invoice) => isPaidByCredit(invoice) && invoice.reason === "manual";

const amount = ({ currency }: Invoice, cents: number) => formatMoney(cents, currency);

function started(after: Subscription, paid: Invoice | undefined): Description {
  const { name } = planOf(after.plan);
  if (after.status === "trialing") {
    return { tone: "good", title: `The ${name} trial started`, label: "Trial started" };
  }
  return {
    tone: "good",
    title: paid
      ? `${name} started with a payment of ${amount(paid, paid.amount_paid)}`
      : `${name} started`,
    label: `${name} started`,
  };
}

function ended(before: Subscription, after: Subscription | null): Description {
  const { name } = planOf(before.plan);
  const unpaid = after?.cancel_reason === "payment_failed";
  return {
    tone: "quiet",
    title: unpaid ? `${name} ended, because it wasn't paid` : `${name} ended`,
    label: `${name} ended`,
    at: after?.ended_at ?? before.cancel_at,
  };
}

function late(after: Subscription, open: Invoice | undefined): Description {
  return {
    tone: "bad",
    title: open
      ? `The payment of ${amount(open, open.amount_due)} failed`
      : `The payment for ${planOf(after.plan).name} failed`,
    label: "Not paid",
    at: after.late_invoice?.finalized_at,
  };
}

function paidLate(paid: Invoice | undefined): Description {
  return {
    tone: "good",
    title: paid
      ? `The late payment of ${amount(paid, paid.amount_paid)} arrived`
      : "The late payment arrived",
    label: "Paid late",
    at: paid?.paid_at,
  };
}

function creditAfter(invoices: Invoice[]): string {
  const credit = invoices.find(({ total }) => total < 0);
  return credit ? ` and left a credit of ${amount(credit, -credit.total)}` : "";
}

function switched(before: Subscription, after: Subscription, invoices: Invoice[]): Description {
  const [from, to] = [planOf(before.plan), planOf(after.plan)];
  const paid = invoices.find(isPaid);
  const price = paid ? ` for ${amount(paid, paid.amount_paid)}` : "";
  return {
    tone: "good",
    title: `${from.name} changed to ${to.name}${price}${creditAfter(invoices)}`,
    label: `Changed to ${to.name}`,
  };
}

function cancelled({ plan, cancel_at }: Subscription): Description {
  if (cancel_at) {
    return {
      tone: "quiet",
      title: `${planOf(plan).name} was set to end on ${formatDay(cancel_at)}`,
      label: "Cancelled",
    };
  }
  return { tone: "good", title: "The cancellation was undone", label: "Cancellation undone" };
}

function trialEnded({ due_invoice }: Subscription): Description {
  const due = due_invoice ? ` and ${formatMoney(due_invoice.amount_due)} is due` : "";
  return { tone: "quiet", title: `The trial ended${due}`, label: "Trial ended" };
}

function charged(before: Subscription | null, after: Subscription, paid: Invoice): Description {
  const price = amount(paid, paid.amount_paid);
  return {
    tone: "good",
    title:
      before?.status === "trialing"
        ? `The trial ended and ${price} was paid`
        : `${price} was paid for ${planOf(after.plan).name}`,
    label: `Paid ${price}`,
    at: paid.paid_at,
  };
}

function covered(after: Subscription, invoice: Invoice): Description {
  const price = amount(invoice, invoice.total);
  if (isUsedUpCredit(invoice)) {
    return {
      tone: "quiet",
      title: `The credit of ${price} was used up`,
      label: "Credit used up",
      at: invoice.paid_at,
    };
  }
  return {
    tone: "good",
    title: `The credit paid ${price} for ${planOf(after.plan).name}`,
    label: "Paid by credit",
    at: invoice.paid_at,
  };
}

function returned(invoice: Invoice): Description {
  const price = amount(invoice, invoice.refunded);
  return { tone: "quiet", title: `${price} went back to the card`, label: `Refunded ${price}` };
}

const names = (features: readonly Feature[]) =>
  formatList(features.map((feature) => FEATURE_NAMES[feature]));

function compareFeatures(before: Access, after: Access) {
  return {
    added: after.features.filter((feature) => !before.features.includes(feature)),
    removed: before.features.filter((feature) => !after.features.includes(feature)),
  };
}

function switchedFeatures(before: Access, after: Access): Description | null {
  const { added, removed } = compareFeatures(before, after);
  const [features, on] = added.length > 0 ? [added, true] : [removed, false];
  if (features.length === 0) {
    return null;
  }
  return {
    tone: on ? "good" : "quiet",
    title: `${names(features)} ${features.length > 1 ? "were" : "was"} turned ${on ? "on" : "off"}`,
    label: null,
  };
}

function describeChange({ event, before, after, invoices }: TimelineEntry): Description | null {
  const [old, now] = [before.subscription, after.subscription];
  const paid = invoices.find(isPaid);
  const credited = invoices.find(isPaidByCredit);
  const open = invoices.find(({ status }) => status === "open");
  const refunded = invoices.find((invoice) => invoice.refunded > 0);
  if (isLive(old) && !isLive(now)) {
    return ended(old, now);
  }
  if (!isLive(now)) {
    return refunded ? returned(refunded) : null;
  }
  if (!isLive(old)) {
    return started(now, paid);
  }
  if (now.status === "past_due" && old.status !== "past_due") {
    return late(now, open);
  }
  if (now.status !== "past_due" && old.status === "past_due") {
    return paidLate(paid);
  }
  if (after.access.read_only && !before.access.read_only) {
    return {
      tone: "bad",
      title: "The account became read only",
      label: "Read only",
      text: "Everything stays visible, but nothing can be changed until the payment arrives.",
      at: before.access.valid_until,
    };
  }
  if (now.plan !== old.plan) {
    return switched(old, now, invoices);
  }
  if (now.seats !== old.seats) {
    return {
      tone: "good",
      title: `${planOf(now.plan).name} went from ${old.seats} to ${now.seats} seats${creditAfter(invoices)}`,
      label: `${now.seats} seats`,
    };
  }
  if (now.cancel_at !== old.cancel_at) {
    return cancelled(now);
  }
  if (refunded) {
    return returned(refunded);
  }
  if (paid) {
    return charged(old, now, paid);
  }
  if (credited) {
    return covered(now, credited);
  }
  if (old.status === "trialing" && now.status === "active") {
    return trialEnded(now);
  }
  if (event.type === "invoice.payment_failed" && now.status !== "past_due") {
    return {
      tone: "bad",
      title: "The card was declined",
      label: "Card declined",
      text: `${planOf(now.plan).name} stays as it was, because the change wasn't paid.`,
    };
  }
  return switchedFeatures(before.access, after.access);
}

const planWithSeats = ({ access, subscription }: State) =>
  nameWithSeats(access.plan, subscription?.seats ?? null);

function compareAccess(before: State, after: State) {
  const [old, now] = [before.access, after.access];
  const { added, removed } = compareFeatures(old, now);
  const from = formatProjects(old.projects).toLowerCase();
  const to = formatProjects(now.projects).toLowerCase();
  return [
    old.plan !== now.plan && `Plan from ${planWithSeats(before)} to ${planWithSeats(after)}`,
    old.projects !== now.projects && `Projects from ${from} to ${to}`,
    added.length > 0 && `${names(added)} on`,
    removed.length > 0 && `${names(removed)} off`,
    old.read_only !== now.read_only && `Read only ${now.read_only ? "on" : "off"}`,
    Boolean(old.banner) !== Boolean(now.banner) && `Warning ${now.banner ? "on" : "off"}`,
  ];
}

function compareSubscriptions({ before, after, invoices }: TimelineEntry) {
  const old = isLive(before.subscription) ? before.subscription : null;
  const now = after.subscription;
  if (!isLive(now)) {
    return [];
  }
  const usedUp = invoices.find(isUsedUpCredit);
  const paid = invoices.some(
    (invoice) =>
      (isPaid(invoice) && invoice.refunded === 0) ||
      (isPaidByCredit(invoice) && invoice !== usedUp),
  );
  return [
    old?.status === "trialing" && now.status === "active" && !paid && "Trial over",
    old?.plan === now.plan && old.seats !== now.seats && `Seats from ${old.seats} to ${now.seats}`,
    now.cancel_at && now.cancel_at !== old?.cancel_at && `Ends on ${formatDay(now.cancel_at)}`,
    old?.cancel_at && !now.cancel_at && `Goes on after ${formatDay(old.cancel_at)}`,
    paid && now.status === "active" && `Paid until ${formatDay(now.period_end)}`,
    usedUp && `Credit from ${amount(usedUp, usedUp.total)} to ${amount(usedUp, 0)}`,
  ];
}

const listChanges = (entry: TimelineEntry): string[] =>
  [...compareAccess(entry.before, entry.after), ...compareSubscriptions(entry)].filter(
    (change) => typeof change === "string",
  );

export const isOwnStep = ({ event }: TimelineEntry) => event.source === "evergreen";

function descriptionOf(entry: TimelineEntry): Description | null | undefined {
  if (isOwnStep(entry)) {
    return OWN_STEPS[entry.event.type];
  }
  const description = describeChange(entry);
  if (entry.event.source !== "reconciliation") {
    return description;
  }
  return description ? { ...description, text: "A comparison with Stripe found this." } : CORRECTED;
}

const isRepeatWithoutChange = ({ again, changed, invoices }: TimelineEntry) =>
  again && changed.length === 0 && invoices.length === 0;

export function describeEntry(entry: TimelineEntry): EntrySummary | null {
  if (isRepeatWithoutChange(entry)) {
    return null;
  }
  const description = descriptionOf(entry);
  if (!description) {
    return null;
  }
  return { ...description, at: description.at ?? entry.at, changes: listChanges(entry) };
}
