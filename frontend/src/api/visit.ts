import { storage } from "@/lib/storage";

export type Visit = {
  remember: (ends: string) => void;
  forget: () => void;
  ends: () => Date | null;
};

function makeVisit(key: string): Visit {
  return {
    remember: (ends) => storage("localStorage")?.setItem(key, ends),
    forget: () => storage("localStorage")?.removeItem(key),
    ends: () => {
      const ends = new Date(storage("localStorage")?.getItem(key) ?? 0);
      return ends > new Date() ? ends : null;
    },
  };
}

export const demoVisit = makeVisit("demo-ends");
export const operatorVisit = makeVisit("operator-ends");

const LOGIN_FROM = "login-from";

export const rememberAddress = (address: string) =>
  storage("sessionStorage")?.setItem(LOGIN_FROM, address);

export const addressBeforeLogin = () =>
  storage("sessionStorage")?.getItem(LOGIN_FROM) ?? "/operator";
