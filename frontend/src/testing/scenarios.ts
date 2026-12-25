import type { ChangePreview, SentEmail, TimelineEntry } from "@/api/queries";
import {
  FAILED,
  FREE_STATE,
  GRACE_ENDS,
  makeEntry,
  makeInvoice,
  makeOwnStep,
  makeState,
  makeSubscription,
  REMINDED,
  RENEWS,
  TODAY,
  TRIAL_ENDS,
} from "@/testing/fixtures";

const PAID = "2026-12-29T14:50:20Z";
const NEXT_PERIOD = "2027-02-28T13:50:20Z";
const TRIAL_ENDS_SOON = "2026-12-26T13:50:20Z";
const READY = "test_helpers.test_clock.ready";

const trial = makeState(
  makeSubscription({ status: "trialing", trial_end: TRIAL_ENDS, period_end: TRIAL_ENDS }),
);
const paid = makeState(makeSubscription({ period_start: TRIAL_ENDS, period_end: RENEWS }));
const unpaid = makeSubscription({
  status: "past_due",
  period_start: RENEWS,
  period_end: NEXT_PERIOD,
  late_invoice: { id: "in_3", finalized_at: FAILED },
});
const late = makeState(unpaid, { banner: "payment_failed", valid_until: GRACE_ENDS });
const readOnly = makeState(unpaid, { banner: "read_only", read_only: true });

const makeUnchangedEntries = (at: string, state: typeof trial, types: string[]) =>
  types.map((type) => makeEntry(type, state, state, { at }));

const free = makeInvoice({
  id: "in_1",
  number: "EVG-0001",
  total: 0,
  amount_due: 0,
  amount_paid: 0,
});
const first = makeInvoice({
  id: "in_2",
  number: "EVG-0002",
  finalized_at: PAID,
  paid_at: PAID,
});
const open = makeInvoice({
  id: "in_3",
  number: "EVG-0003",
  finalized_at: FAILED,
  status: "open",
  amount_paid: 0,
});

export const trialInvoices = [free];
export const paidInvoices = [first, free];
export const lateInvoices = [open, first, free];

export const trialEntries: TimelineEntry[] = [
  makeEntry("customer.subscription.created", FREE_STATE, trial, { at: TODAY, invoices: [free] }),
  ...makeUnchangedEntries(TODAY, trial, [
    "customer.updated",
    "entitlements.active_entitlement_summary.updated",
    "checkout.session.completed",
    "invoice.paid",
    "customer.subscription.updated",
  ]),
].reverse();

export const paidEntries: TimelineEntry[] = [
  makeEntry("invoice.paid", trial, paid, { at: "2026-12-29T14:55:20Z", invoices: [first] }),
  ...makeUnchangedEntries("2026-12-29T14:55:20Z", paid, ["customer.subscription.updated", READY]),
  makeOwnStep("email.trial_ending", trial, TRIAL_ENDS_SOON),
  makeOwnStep("email.payment_received", paid, PAID),
]
  .reverse()
  .concat(trialEntries);

export const lateEntries: TimelineEntry[] = [
  makeEntry("invoice.payment_failed", paid, late, { at: "2027-01-29T14:55:20Z", invoices: [open] }),
  ...makeUnchangedEntries("2027-01-29T14:55:20Z", late, ["customer.subscription.updated", READY]),
  makeOwnStep("late_payment.first_email", late, FAILED),
]
  .reverse()
  .concat(paidEntries);

export const readOnlyEntries: TimelineEntry[] = [
  makeEntry(READY, late, readOnly, { at: "2027-02-05T14:55:20Z" }),
  makeOwnStep("late_payment.reminder", readOnly, REMINDED),
  makeOwnStep("late_payment.read_only", readOnly, GRACE_ENDS),
]
  .reverse()
  .concat(lateEntries);

const emails: [string, SentEmail["kind"], string, string][] = [
  [
    "late_payment.read_only",
    "read_only",
    "Your account is read only now",
    "We tried for 7 days and couldn't charge your card $10.00 for Evergreen Pro.\n\nFix your card on your account page and everything works again.",
  ],
  [
    "late_payment.reminder",
    "payment_reminder",
    "Your payment is still open",
    "We still couldn't charge your card $10.00 for Evergreen Pro.\n\nYour account only keeps working until 5 February 2027. Fix your card on your account page before then.",
  ],
  [
    "late_payment.first_email",
    "payment_failed",
    "Your payment didn't go through",
    "We couldn't charge your card $10.00 for Evergreen Pro.\n\nEverything keeps working until 5 February 2027. Fix your card on your account page before then and we'll charge it right away.",
  ],
  [
    "email.payment_received",
    "payment_received",
    "Thanks for your payment of $10.00",
    "We got your payment of $10.00. Invoice EVG-0002 is on your account page.",
  ],
  [
    "email.trial_ending",
    "trial_ending",
    "Your trial ends on 29 December 2026",
    "Your free trial of Evergreen Pro ends on 29 December 2026. After that it costs $10.00 a month.\n\nIf you don't want to keep it, cancel before then on your account page and you won't pay anything.",
  ],
];

const emailsOf = (entries: readonly TimelineEntry[]): SentEmail[] =>
  emails.flatMap(([type, kind, subject, text]) =>
    entries
      .filter(({ event }) => event.type === type)
      .map(({ id, at }) => ({ id, at, kind, subject, text })),
  );

export const paidEmails = emailsOf(paidEntries);
export const lateEmails = emailsOf(lateEntries);
export const readOnlyEmails = emailsOf(readOnlyEntries);

export const upgradeEntry = makeEntry(
  "customer.subscription.updated",
  paid,
  makeState(makeSubscription({ plan: "team", seats: 10, period_start: TRIAL_ENDS })),
  {
    at: "2027-01-01T14:00:39Z",
    invoices: [makeInvoice({ id: "in_4", total: 5323, amount_due: 5323, amount_paid: 5323 })],
  },
);

const credit = makeInvoice({
  id: "in_5",
  number: "EVG-0005",
  finalized_at: "2027-01-02T09:00:00Z",
  reason: "subscription_update",
  total: -4992,
  amount_due: 0,
  amount_paid: 0,
});

export const creditInvoices = [credit, ...paidInvoices];

export const downgradeEntry = makeEntry("customer.subscription.updated", upgradeEntry.after, paid, {
  at: "2027-01-02T09:00:00Z",
  invoices: [credit],
});

export const refundedInvoices = [{ ...first, refunded: 1000 }, free];

export const refundEntry = makeEntry("charge.refunded", paid, paid, {
  at: "2026-12-30T09:00:00Z",
  invoices: [{ ...first, refunded: 1000 }],
});

export const PREVIEW: ChangePreview = {
  id: "0e0d2f3e-6f1c-4a0a-9a35-0d5f0a1b2c3d",
  plan: "team",
  seats: 10,
  currency: "usd",
  due_today: 5323,
  credit: 0,
  monthly_price: 6000,
  lines: [
    { description: "Unused time on Pro after 01 Jan 2027", amount: -677 },
    { description: "Remaining time on 10 × Team after 01 Jan 2027", amount: 6000 },
  ],
  ends_trial: false,
  expires_at: "2027-01-01T14:05:39Z",
};
