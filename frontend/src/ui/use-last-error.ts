import { shallowRef, watch } from "vue";
import type { Query } from "@/api/queries";

export function useLastError(query: () => Query<unknown>) {
  const lastError = shallowRef<Error | null>(null);

  watch(
    [query, () => query().error, () => query().data],
    ([now, error, data], [before]) => {
      if (error || now !== before || data !== undefined) {
        lastError.value = error;
      }
    },
    { flush: "sync", immediate: true },
  );

  return lastError;
}
