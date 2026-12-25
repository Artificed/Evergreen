import type { Description } from "@/timeline/describe-entry";

const QUIET = { tone: "quiet", label: null } as const;

export const OWN_STEPS: Readonly<Record<string, Description>> = {
  "email.payment_received": { ...QUIET, title: "Evergreen sent a receipt", hasEmail: true },
  "email.subscription_ended": {
    ...QUIET,
    title: "Evergreen sent an email about the end of the plan",
    hasEmail: true,
  },
  "email.trial_ending": {
    ...QUIET,
    title: "Evergreen sent an email about the end of the trial",
    label: "Trial ends soon",
    hasEmail: true,
  },
  "late_payment.first_email": {
    ...QUIET,
    title: "Evergreen sent an email about the failed payment",
    text: "A reminder follows in 3 days if the payment is still open.",
    hasEmail: true,
  },
  "late_payment.reminder": {
    ...QUIET,
    title: "Evergreen sent a reminder",
    label: "Reminder",
    text: "The account becomes read only 7 days after the failed payment.",
    hasEmail: true,
  },
  "late_payment.read_only": {
    ...QUIET,
    title: "Evergreen sent the last email about the payment",
    hasEmail: true,
  },
  "late_payment.paid": { ...QUIET, title: "The reminders stopped, because the payment arrived" },
  "late_payment.ended": { ...QUIET, title: "The reminders stopped, because the plan ended" },
  "refund.requested": { ...QUIET, title: "The assistant asked for a refund" },
  "refund.approved": { ...QUIET, title: "The refund was approved" },
  "refund.rejected": { ...QUIET, title: "The refund was rejected" },
};
