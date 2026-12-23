import { type AccountState, stateOf } from "@/account/account-state";
import type { Invoice, Me } from "@/api/queries";
import EXAMPLES from "@/assistant/examples.json" with { type: "json" };

const FOR_STATES: Record<Exclude<AccountState["kind"], "active">, readonly string[]> = {
  new: EXAMPLES.free,
  first_payment_failed: EXAMPLES.free,
  ended: EXAMPLES.ended,
  read_only: EXAMPLES.read_only,
  late: EXAMPLES.late,
  ending: EXAMPLES.ending,
  trial: EXAMPLES.trial,
};

export function examplesFor(me: Me, invoices: readonly Invoice[]): readonly string[] {
  const { kind } = stateOf(me);
  if (kind !== "active") {
    return FOR_STATES[kind];
  }
  const payments = invoices.filter(({ amount_paid }) => amount_paid > 0);
  return [
    payments.length > 1 ? EXAMPLES.more_payments : EXAMPLES.one_payment,
    me.plan === "team" ? EXAMPLES.team : EXAMPLES.pro,
    EXAMPLES.refund,
    EXAMPLES.trick,
  ];
}
