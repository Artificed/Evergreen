import { type InjectionKey, inject } from "vue";
import type { Me, Query } from "@/api/queries";
import type { DescribedEntry } from "@/timeline/entries";

export type AccountContext = {
  readonly me: Me;
  readonly timeline: Query<DescribedEntry[]>;
  readonly waitFor: (news: string) => void;
};

export const ACCOUNT: InjectionKey<AccountContext> = Symbol("account");

export function useAccount(): AccountContext {
  const account = inject(ACCOUNT);
  if (!account) {
    throw new Error("This part only works inside the account page");
  }
  return account;
}
