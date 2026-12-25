import type { Schema } from "@/api/client";
import type { Experiment, ExperimentKind, Invoice, Me, TimelineEntry } from "@/api/queries";
import type { Question, Refund } from "@/assistant/queries";
import type { CustomerSummary, FailedEvent, WaitingRequest, Workflow } from "@/operator/queries";
import { FEATURE_NAMES, type Feature, planOf } from "@/plans/plans";

type State = Schema<"CustomerState">;
type Subscription = Schema<"SubscriptionState">;
type Access = Schema<"AccessState">;

const FEATURES = Object.keys(FEATURE_NAMES) as Feature[];

export const TOMORROW = new Date(Date.now() + 86_000_000).toISOString();
export const TODAY = "2026-12-22T13:50:20Z";
export const TRIAL_ENDS = "2026-12-29T13:50:20Z";
export const RENEWS = "2027-01-29T13:50:20Z";
export const FAILED = "2027-01-29T14:50:20Z";
export const REMINDED = "2027-02-01T14:50:20Z";
export const GRACE_ENDS = "2027-02-05T14:50:20Z";

export function makeMe(changes: Partial<Me> = {}): Me {
  const plan = planOf(changes.plan ?? "free");
  return {
    id: "cus-1",
    plan: plan.id,
    seats: null,
    projects: plan.projects,
    features: FEATURES.map((feature) => ({
      feature,
      allowed: plan.features.includes(feature),
      read_only: changes.read_only ?? false,
    })),
    read_only: false,
    banner: null,
    status: null,
    credit: 0,
    next_payment_at: null,
    next_payment_amount: null,
    period_ends_at: null,
    trial_ends_at: null,
    ends_at: null,
    read_only_at: null,
    now: TODAY,
    moving_to: null,
    next_payment_fails: false,
    experiment: null,
    expires_at: TOMORROW,
    version: 0,
    ...changes,
  };
}

export const onTrial = (changes: Partial<Me> = {}) =>
  makeMe({
    plan: "pro",
    seats: 1,
    status: "trialing",
    trial_ends_at: TRIAL_ENDS,
    next_payment_at: TRIAL_ENDS,
    next_payment_amount: 1000,
    period_ends_at: TRIAL_ENDS,
    version: 6,
    ...changes,
  });

export const onPro = (changes: Partial<Me> = {}) =>
  makeMe({
    plan: "pro",
    seats: 1,
    status: "active",
    next_payment_at: RENEWS,
    next_payment_amount: 1000,
    period_ends_at: RENEWS,
    version: 6,
    ...changes,
  });

export const isLate = (changes: Partial<Me> = {}) =>
  onPro({
    status: "past_due",
    banner: "payment_failed",
    next_payment_at: null,
    read_only_at: GRACE_ENDS,
    now: "2027-01-31T14:50:20Z",
    ...changes,
  });

export const isReadOnly = (changes: Partial<Me> = {}) =>
  isLate({
    banner: "read_only",
    read_only: true,
    read_only_at: null,
    now: GRACE_ENDS,
    ...changes,
  });

export function makeSubscription(changes: Partial<Subscription> = {}): Subscription {
  return {
    id: "sub_1",
    status: "active",
    plan: "pro",
    seats: 1,
    created: TODAY,
    period_start: TODAY,
    period_end: RENEWS,
    trial_end: null,
    cancel_at: null,
    late_invoice: null,
    ...changes,
  };
}

export function makeState(subscription: Subscription | null, access: Partial<Access> = {}): State {
  const plan = planOf(access.plan ?? subscription?.plan ?? "free");
  return {
    subscription,
    access: {
      plan: plan.id,
      projects: plan.projects,
      features: [...plan.features],
      read_only: false,
      banner: null,
      valid_until: subscription?.cancel_at ?? null,
      ...access,
    },
  };
}

export const FREE_STATE = makeState(null);

export function makeInvoice(changes: Partial<Invoice> = {}): Invoice {
  return {
    id: "in_1",
    number: "EVG-0001",
    status: "paid",
    finalized_at: TODAY,
    reason: "subscription_cycle",
    currency: "usd",
    total: 1000,
    amount_due: 1000,
    amount_paid: 1000,
    refunded: 0,
    lines: [{ description: "1 × Pro (at $10.00 / month)", amount: 1000 }],
    page_url: "https://invoice.stripe.com/i/test",
    pdf_url: "https://pay.stripe.com/invoice/test/pdf",
    ...changes,
  };
}

export const makeExperiment = (
  kind: ExperimentKind,
  changes: Partial<Experiment> = {},
): Experiment => ({
  kind,
  event_type: kind === "resend" ? "invoice.paid" : null,
  started_at: TODAY,
  sent: kind === "crash" ? 1 : 10,
  handled: 0,
  changed: 0,
  crashed_at: null,
  handled_at: null,
  ...changes,
});

let entries = 0;

export function makeEntry(
  type: string,
  before: State,
  after: State = before,
  changes: Partial<TimelineEntry> = {},
): TimelineEntry {
  entries += 1;
  return {
    id: `evt_${entries}`,
    version: entries,
    at: TODAY,
    tries: 1,
    again: false,
    event: { source: "stripe", type, resource_id: null },
    changed: before === after ? [] : ["access.plan"],
    before,
    after,
    invoices: [],
    ...changes,
  };
}

export function makeOwnStep(type: string, state: State, at: string): TimelineEntry {
  return makeEntry(type, state, state, {
    id: `${type.replace(".", "_")}_${at}`,
    at,
    event: { source: "evergreen", type, resource_id: "in_1" },
  });
}

export const makeCorrection = (before: State, after: State = before, at = TODAY): TimelineEntry =>
  makeEntry("reconciliation.corrected", before, after, {
    at,
    event: { source: "reconciliation", type: "reconciliation.corrected", resource_id: null },
  });

export const STRIPE_ID = "cus_Tn3kQ8Zx1LrW5c";
export const CLOCK_ID = "clock_1UpWZbFFNWjs9DojQn4tKx2e";

export const summaryOf = (me: Me, changes: Partial<CustomerSummary> = {}): CustomerSummary => ({
  id: me.id,
  stripe_id: STRIPE_ID,
  clock_id: CLOCK_ID,
  created_at: new Date(Date.now() - 7_500_000).toISOString(),
  expires_at: me.expires_at,
  plan: me.plan,
  status: me.status,
  read_only: me.read_only,
  banner: me.banner,
  ...changes,
});

export const makeFailedEvent = (changes: Partial<FailedEvent> = {}): FailedEvent => ({
  id: "evt_1UpX2aFFNWjs9DojT7vYb0qK",
  type: "customer.subscription.updated",
  customer_id: "cus-1",
  received_at: TODAY,
  failed_at: "2026-12-22T13:53:31Z",
  failed_with: "StripeFailedError",
  tries: 3,
  ...changes,
});

export const makeWorkflow = (changes: Partial<Workflow> = {}): Workflow => ({
  invoice_id: "in_1UpXbKFFNWjs9DojH2mPq9Zd",
  status: "running",
  started_at: "2026-12-22T14:00:00Z",
  ended_at: null,
  next_step: "read_only",
  due_at: GRACE_ENDS,
  ...changes,
});

export const makeQuestion = (changes: Partial<Question> = {}): Question => ({
  id: "question-1",
  text: "What happens if I cancel today?",
  asked_at: new Date(Date.now() - 300_000).toISOString(),
  state: "answered",
  answer: "Everything keeps working until 29 January 2027. After that the account moves to Free.",
  suggestion: null,
  refund: null,
  person: null,
  ...changes,
});

export const forPerson = (changes: Partial<Question> = {}): Question =>
  makeQuestion({
    text: "Can you send the invoice to my company?",
    answer:
      "Evergreen's records don't show that. Use the \"Ask a person\" button under this answer.",
    person: { sent_at: TODAY, answer: null, answered_at: null },
    ...changes,
  });

export const makeRefund = (changes: Partial<Refund> = {}): Refund => ({
  invoice_id: "in_2",
  number: "EVG-0002",
  amount: 1000,
  currency: "usd",
  state: "waiting",
  asked_at: TRIAL_ENDS,
  decided_at: null,
  note: null,
  ...changes,
});

export const wantsRefund = (changes: Partial<Refund> = {}, id = "question-2"): Question =>
  makeQuestion({
    id,
    text: "Please give me my last payment back.",
    answer:
      "A refund of $10.00 for invoice EVG-0002 is requested. A person at Evergreen decides about it.",
    refund: makeRefund(changes),
  });

export const makeRequest = (
  question: Question = wantsRefund(),
  changes: Partial<WaitingRequest> = {},
): WaitingRequest => ({
  customer_id: "cus-1",
  question,
  facts:
    "Today is 29 December 2026.\n\nThe plan is Pro. It costs $10.00 a month.\nThe last payment was $10.00 on 29 December 2026, for invoice EVG-0002.",
  ...changes,
});
