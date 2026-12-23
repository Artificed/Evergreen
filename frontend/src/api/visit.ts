function storage(): Storage | null {
  try {
    return window.localStorage;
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
    remember: (ends) => storage()?.setItem(key, ends),
    forget: () => storage()?.removeItem(key),
    ends: () => {
      const ends = new Date(storage()?.getItem(key) ?? 0);
      return ends > new Date() ? ends : null;
    },
  };
}

export const demoVisit = makeVisit("demo-ends");
