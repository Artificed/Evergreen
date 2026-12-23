function storage(name: "localStorage" | "sessionStorage"): Storage | null {
  try {
    return window[name];
  } catch {
    return null;
  }
}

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

const PLACE = "login-from";

export const rememberPlace = (address: string) =>
  storage("sessionStorage")?.setItem(PLACE, address);

export const placeBefore = () => storage("sessionStorage")?.getItem(PLACE) ?? "/operator";
