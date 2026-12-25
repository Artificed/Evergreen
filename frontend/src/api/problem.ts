import type { components } from "@/api/schema";

type NameIn<Type> = Type extends `${string}#${infer Name}` ? Name : never;
type Code =
  NameIn<components["schemas"]["Problem"]["type"]> | "blocked" | "offline" | "too-many-requests";

const CODES: Record<number, Code> = {
  0: "offline",
  401: "login-needed",
  403: "blocked",
  404: "not-found",
  429: "too-many-requests",
};
const TEMPORARY = new Set<Code>([
  "billing-unavailable",
  "clock-moving",
  "offline",
  "request-in-progress",
  "too-many-requests",
]);
const MISSING = new Set<Code>(["customer-not-found"]);
const SIGNED_OUT = new Set<Code>(["account-gone", "login-needed", "session-over"]);

type Body = { type?: unknown; title?: unknown; request_id?: unknown };

const textOf = (value: unknown) => (typeof value === "string" ? value : null);

export class Problem extends Error {
  override readonly name = "Problem";
  readonly status: number;
  readonly code: Code;
  readonly requestId: string | null;

  constructor(status: number, body?: unknown, options?: ErrorOptions) {
    const { type, title, request_id }: Body = typeof body === "object" && body ? body : {};
    super(textOf(title) ?? `The API answered with status ${status}`, options);
    this.status = status;
    const code = textOf(type)?.split("#")[1] as Code | undefined;
    this.code = code ?? CODES[status] ?? "server-error";
    this.requestId = textOf(request_id);
  }
}

const isOneOf = (codes: Set<Code>, error: unknown) =>
  error instanceof Problem && codes.has(error.code);

export const isTemporary = (error: unknown) => isOneOf(TEMPORARY, error);

export const isSignedOut = (error: unknown) => isOneOf(SIGNED_OUT, error);

export const isMissing = (error: unknown) => isOneOf(MISSING, error);

const EXPLANATIONS: Partial<Record<Code, string>> = {
  "already-subscribed": "You already have a plan. Change that one instead.",
  "billing-unavailable":
    "Stripe didn't answer, but this may have worked anyway. If nothing changes here in a few seconds, try again.",
  blocked: "The firewall blocked this. Wait a few minutes, or write it in other words.",
  "change-in-progress": "Another change is still running. Wait a few seconds and try again.",
  "clock-moving": "The clock is still moving. Try again when it has arrived.",
  "demo-limit":
    "All demo accounts for today are taken. New ones are available after midnight, UTC time.",
  "experiment-limit": "This demo account has used all of its 20 tries.",
  "experiment-running": "The last one is still running. Wait a few seconds and try again.",
  "login-failed": "It took too long, or it came back to another browser. Log in once more.",
  "no-events": "Stripe sent nothing in the last month, so there's no event to send again.",
  "no-subscription": "There's no plan to change yet. Pick one first.",
  "not-allowed": "This login doesn't have operator rights.",
  offline: "The page can't reach Evergreen. Check your connection and try again.",
  "payment-due": "Your new month is charged within an hour. You can change the plan after that.",
  "payment-overdue": "Your last payment is still open. Fix your card first, then change the plan.",
  "preview-gone": "This price is too old. Check it again before you change the plan.",
  "preview-outdated":
    "Something changed since this price was made. Check it again before you change the plan.",
  "question-answered": "Somebody else has already answered this question.",
  "question-limit": "This demo account has used all of its 10 questions.",
  "question-waiting": "The assistant is still working on your last question.",
  "redrive-running": "Events are already on their way back. Try again when they've arrived.",
  "refund-decided": "Somebody else has already decided about this refund.",
  "refund-too-much":
    "A part of this payment became credit after the refund was requested, so it can't all go back. Reject the request instead.",
  "request-in-progress": "This is still running. Give it a few seconds.",
  "same-plan": "You already have this plan with this many seats.",
  "set-to-cancel": "Your plan is set to end. Undo the cancellation first, then change it.",
  "too-many-requests": "That was a lot at once. Wait a few seconds and try again.",
  "visitor-limit":
    "10 demo accounts were already started from your network today. The next one is possible after midnight, UTC time.",
};

export function explain(error: unknown): string {
  const known = error instanceof Problem ? EXPLANATIONS[error.code] : undefined;
  return known ?? "Something went wrong on our side. Try again in a moment.";
}
