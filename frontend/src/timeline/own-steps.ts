import type { Story } from "@/timeline/describe-entry";

const QUIET = { tone: "quiet", label: null, decision: null } as const;

const stopped = (reason: string): Story => ({
  ...QUIET,
  title: "The reminders stopped early",
  decision: `Send nothing else, because ${reason}`,
});

export const OWN_STEPS: Readonly<Record<string, Story>> = {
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
    decision: "Wait 3 days for a card that works, then send a reminder",
    hasEmail: true,
  },
  "late_payment.reminder": {
    ...QUIET,
    title: "Evergreen sent a reminder",
    label: "Reminder",
    decision: "Wait until the 7 days are over, then make the account read only",
    hasEmail: true,
  },
  "late_payment.read_only": {
    ...QUIET,
    title: "Evergreen sent the last email about the payment",
    decision: "Stop the reminders, because the 7 days are over",
    hasEmail: true,
  },
  "late_payment.paid": stopped("the payment arrived"),
  "late_payment.ended": stopped("the plan ended"),
};
