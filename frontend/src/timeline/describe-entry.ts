import type { Tone } from "@/account/account-state";
import type { Schema } from "@/api/client";
import type { TimelineEntry } from "@/api/queries";
import { formatDay, formatList, formatLongDay, formatMoney } from "@/lib/format";
import { FEATURE_NAMES, type Feature, formatProjects, planOf } from "@/plans/plans";
import { OWN_STEPS } from "@/timeline/own-steps";

type Subscription = Schema<"SubscriptionState">;
type Access = Schema<"AccessState">;
type Invoice = Schema<"ChangedInvoice">;

export type Story = {
  tone: Tone;
  title: string;
  label: string | null;
  decision: string | null;
  at?: string | null | undefined;
  hasEmail?: boolean;
};
export type EntrySummary = Omit<Story, "at"> & { at: string; changes: string[] };

const LIVE = new Set(["active", "past_due", "trialing"]);

const CORRECTED: Story = {
  tone: "quiet",
  title: "A comparison with Stripe fixed the account",
  label: "Fixed",
  decision: "Save again what was missing",
};

const isLive = (subscription: Subscription | null): subscription is Subscription =>
  subscription !== null && LIVE.has(subscription.status);

const amount = ({ currency }: Invoice, cents: number) => formatMoney(cents, currency);

function started(after: Subscription, paid: Invoice | undefined): Story {
  const { name } = planOf(after.plan);
  if (after.status === "trialing") {
    return {
      tone: "good",
      title: `The ${name} trial started`,
      label: "Trial started",
      decision: `Turn on everything in ${name} until ${formatLongDay(after.trial_end ?? after.period_end)}`,
    };
  }
  return {
    tone: "good",
    title: paid
      ? `${name} started with a payment of ${amount(paid, paid.amount_paid)}`
      : `${name} started`,
    label: `${name} started`,
    decision: `Turn on everything in ${name}`,
  };
}

function ended(before: Subscription, after: Subscription | null): Story {
  const { name } = planOf(before.plan);
  const unpaid = after?.cancel_reason === "payment_failed";
  return {
    tone: "quiet",
    title: unpaid ? `${name} ended, because it wasn't paid` : `${name} ended`,
    label: `${name} ended`,
    decision: "Move the account to Free and keep every project",
    at: after?.ended_at ?? before.cancel_at,
  };
}

function late(after: Subscription, access: Access, open: Invoice | undefined): Story {
  const { name } = planOf(after.plan);
  const ends = access.valid_until ? ` until ${formatLongDay(access.valid_until)}` : "";
  return {
    tone: "bad",
    title: open
      ? `The payment of ${amount(open, open.amount_due)} failed`
      : `The payment for ${name} failed`,
    label: "Not paid",
    decision: `Keep everything in ${name} on${ends} and show a warning`,
    at: after.late_invoice?.finalized_at,
  };
}

function paidLate({ plan }: Subscription, paid: Invoice | undefined): Story {
  return {
    tone: "good",
    title: paid
      ? `The late payment of ${amount(paid, paid.amount_paid)} arrived`
      : "The late payment arrived",
    label: "Paid late",
    decision: `Remove the warning and keep ${planOf(plan).name} on`,
    at: paid?.paid_at,
  };
}

function switched(before: Subscription, after: Subscription, paid: Invoice | undefined): Story {
  const [from, to] = [planOf(before.plan), planOf(after.plan)];
  const price = paid?.amount_paid ? ` for ${amount(paid, paid.amount_paid)}` : "";
  const smaller = to.monthly_cents < from.monthly_cents;
  return {
    tone: "good",
    title: `${from.name} changed to ${to.name}${price}`,
    label: `Changed to ${to.name}`,
    decision: smaller
      ? `Turn off what ${to.name} doesn't have and keep every project`
      : `Turn on everything in ${to.name}`,
  };
}

function cancelled({ plan, cancel_at }: Subscription): Story {
  const { name } = planOf(plan);
  if (cancel_at) {
    return {
      tone: "quiet",
      title: `${name} was set to end on ${formatDay(cancel_at)}`,
      label: "Cancelled",
      decision: "Keep everything on until then",
    };
  }
  return {
    tone: "good",
    title: "The cancellation was undone",
    label: "Kept",
    decision: `Keep ${name} on`,
  };
}

function charged(before: Subscription | null, after: Subscription, paid: Invoice): Story {
  const { name } = planOf(after.plan);
  const price = amount(paid, paid.amount_paid);
  const first = before?.status === "trialing";
  return {
    tone: "good",
    title: first ? `The trial ended and ${price} was paid` : `${price} was paid for ${name}`,
    label: `Paid ${price}`,
    decision: `Keep ${name} on until ${formatLongDay(after.period_end)}`,
    at: paid.paid_at,
  };
}

function returned(invoice: Invoice): Story {
  const price = amount(invoice, invoice.refunded);
  return {
    tone: "quiet",
    title: `${price} went back to the card`,
    label: `Refunded ${price}`,
    decision: "Note it on the invoice and leave the plan as it is",
  };
}

const names = (features: readonly Feature[]) =>
  formatList(features.map((feature) => FEATURE_NAMES[feature]));

function compareFeatures(before: Access, after: Access) {
  return {
    added: after.features.filter((feature) => !before.features.includes(feature)),
    removed: before.features.filter((feature) => !after.features.includes(feature)),
  };
}

function switchedFeatures(before: Access, after: Access): Story | null {
  const { added, removed } = compareFeatures(before, after);
  const [features, on] = added.length > 0 ? [added, true] : [removed, false];
  if (features.length === 0) {
    return null;
  }
  const { name } = planOf(after.plan);
  return {
    tone: on ? "good" : "quiet",
    title: `${names(features)} ${features.length > 1 ? "were" : "was"} turned ${on ? "on" : "off"}`,
    label: null,
    decision: on
      ? `Turn on what Stripe confirmed for ${name}`
      : `Turn off what Stripe doesn't list for ${name} anymore`,
  };
}

function tell({ event, before, after, invoices }: TimelineEntry): Story | null {
  const [old, now] = [before.subscription, after.subscription];
  const paid = invoices.find(({ status, amount_paid }) => status === "paid" && amount_paid > 0);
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
    return late(now, after.access, open);
  }
  if (now.status !== "past_due" && old.status === "past_due") {
    return paidLate(now, paid);
  }
  if (after.access.read_only && !before.access.read_only) {
    return {
      tone: "bad",
      title: "The account became read only",
      label: "Read only",
      decision: "Keep everything visible, but allow no changes until it's paid",
      at: before.access.valid_until,
    };
  }
  if (now.plan !== old.plan) {
    return switched(old, now, paid);
  }
  if (now.seats !== old.seats) {
    return {
      tone: "good",
      title: `${planOf(now.plan).name} went from ${old.seats} to ${now.seats} seats`,
      label: `${now.seats} seats`,
      decision: `Let ${now.seats} people in`,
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
  if (event.type === "invoice.payment_failed" && now.status !== "past_due") {
    return {
      tone: "bad",
      title: "The card was declined",
      label: "Card declined",
      decision: `Leave ${planOf(now.plan).name} as it was, because the change wasn't paid`,
    };
  }
  return switchedFeatures(before.access, after.access);
}

function listChanges(before: Access, after: Access): string[] {
  const { added, removed } = compareFeatures(before, after);
  const from = formatProjects(before.projects).toLowerCase();
  const to = formatProjects(after.projects).toLowerCase();
  return [
    before.plan !== after.plan &&
      `Plan from ${planOf(before.plan).name} to ${planOf(after.plan).name}`,
    before.projects !== after.projects && `Projects from ${from} to ${to}`,
    added.length > 0 && `${names(added)} on`,
    removed.length > 0 && `${names(removed)} off`,
    before.read_only !== after.read_only && `Read only ${after.read_only ? "on" : "off"}`,
    Boolean(before.banner) !== Boolean(after.banner) && `Warning ${after.banner ? "on" : "off"}`,
  ].filter((change) => change !== false);
}

export const isOwnStep = ({ event }: TimelineEntry) => event.source === "evergreen";

function storyOf(entry: TimelineEntry): Story | null | undefined {
  if (isOwnStep(entry)) {
    return OWN_STEPS[entry.event.type];
  }
  return tell(entry) ?? (entry.event.source === "reconciliation" ? CORRECTED : null);
}

const isOldNews = ({ again, changed, invoices }: TimelineEntry) =>
  again && changed.length === 0 && invoices.length === 0;

export function describeEntry(entry: TimelineEntry): EntrySummary | null {
  if (isOldNews(entry)) {
    return null;
  }
  const story = storyOf(entry);
  if (!story) {
    return null;
  }
  const changes = listChanges(entry.before.access, entry.after.access);
  return { ...story, at: story.at ?? entry.at, changes };
}
