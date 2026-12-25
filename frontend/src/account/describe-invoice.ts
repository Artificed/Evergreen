import type { Schema } from "@/api/client";
import { formatMoney } from "@/lib/format";

type Invoice = Schema<"ChangedInvoice">;

const SMALLEST_PAYMENT = 50;

const STATUS: Record<Invoice["status"], string> = {
  open: "Not paid",
  paid: "Paid",
  uncollectible: "Given up",
  void: "Cancelled",
};

export const isPaidByCredit = ({ amount_paid, status, total }: Invoice) =>
  status === "paid" && amount_paid === 0 && total >= SMALLEST_PAYMENT;

function describeStatus(invoice: Invoice): string {
  const { amount_paid, refunded, status, total } = invoice;
  if (refunded > 0) {
    return refunded < amount_paid ? "Partly refunded" : "Refunded";
  }
  if (isPaidByCredit(invoice)) {
    return "Paid by credit";
  }
  return total < 0 ? "Credit" : STATUS[status];
}

export function describeInvoice(invoice: Invoice): { amount: string; status: string } {
  const { amount_due, currency, total } = invoice;
  const cents = total < 0 || isPaidByCredit(invoice) ? Math.abs(total) : amount_due;
  return { amount: formatMoney(cents, currency), status: describeStatus(invoice) };
}
