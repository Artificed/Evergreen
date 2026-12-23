import type { Invoice } from "@/api/queries";
import type { Question, Refund } from "@/assistant/queries";
import { formatDay, formatMoney } from "@/lib/format";

const INVOICE_NUMBER = /\b([A-Z0-9]+-\d{4,})\b/;

export type Part = { text: string; page: string | null };

export function linkInvoices(text: string, invoices: readonly Invoice[]): Part[] {
  const pages = new Map(invoices.map(({ number, page_url }) => [number, page_url]));
  return text
    .split(INVOICE_NUMBER)
    .filter((part) => part !== "")
    .map((part) => ({ text: part, page: pages.get(part) ?? null }));
}

export function describeAnswer({ answer, state }: Question): string {
  if (state === "blocked") {
    return "I can only help with questions about your plan, invoices and payments.";
  }
  if (state === "no_budget") {
    return "The assistant has used up its budget for today and is back tomorrow. A person can still answer this.";
  }
  return answer ?? "The assistant couldn't answer this. Try it again in a moment, or ask a person.";
}

export function whyNoAnswer({ state }: Question): string {
  switch (state) {
    case "blocked":
      return "The assistant didn't answer, because this looked like an attack.";
    case "no_budget":
      return "The assistant didn't answer, because its budget for the day was used up.";
    default:
      return "The assistant couldn't answer this.";
  }
}

export function nameRefund({ amount, currency, number }: Refund): string {
  const money = formatMoney(amount, currency);
  return number ? `Refund of ${money} for invoice ${number}` : `Refund of ${money}`;
}

export function describeRefund({ decided_at, state }: Refund): string {
  const day = decided_at ? ` on ${formatDay(decided_at)}` : "";
  switch (state) {
    case "waiting":
      return "Only a person can approve it. In this demo, that can be you.";
    case "approved":
      return `A person approved it${day}. Stripe is sending the money back.`;
    case "refunded":
      return `A person approved it${day}, and the money went back to your card.`;
    case "rejected":
      return `A person rejected it${day}.`;
  }
}
