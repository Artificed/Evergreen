import type { Me } from "@/api/queries";

export type Tone = "good" | "bad" | "quiet";
export type Summary = { tone: Tone; title: string; text: string };

export type AccountState =
  | { kind: "new" }
  | { kind: "first_payment_failed" }
  | { kind: "ended" }
  | { kind: "read_only" }
  | { kind: "late"; until: string }
  | { kind: "ending"; on: string; trial: boolean }
  | { kind: "trial"; until: string }
  | { kind: "active" };

export const TONES: Readonly<Record<AccountState["kind"], Tone>> = {
  new: "quiet",
  first_payment_failed: "bad",
  ended: "quiet",
  read_only: "bad",
  late: "bad",
  ending: "quiet",
  trial: "good",
  active: "good",
};

function stateOfFree({ status }: Me): AccountState {
  if (status === null) {
    return { kind: "new" };
  }
  const unpaid = status === "incomplete" || status === "incomplete_expired";
  return { kind: unpaid ? "first_payment_failed" : "ended" };
}

export function stateOf(me: Me): AccountState {
  if (me.plan === "free") {
    return stateOfFree(me);
  }
  if (me.read_only) {
    return { kind: "read_only" };
  }
  if (me.read_only_at) {
    return { kind: "late", until: me.read_only_at };
  }
  if (me.ends_at) {
    return { kind: "ending", on: me.ends_at, trial: me.trial_ends_at !== null };
  }
  return me.trial_ends_at ? { kind: "trial", until: me.trial_ends_at } : { kind: "active" };
}
