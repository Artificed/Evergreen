import type { Invoice } from "@/api/queries";
import type { Question } from "@/assistant/queries";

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
  return answer ?? "The assistant couldn't answer this. Try it again in a moment, or ask a person.";
}
