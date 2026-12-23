import { shallowRef, watch } from "vue";
import type { Query } from "@/api/queries";

export function useTrouble(query: () => Query<unknown>) {
  const trouble = shallowRef<Error | null>(null);

  watch(
    [query, () => query().error, () => query().data],
    ([now, error, data], [before]) => {
      if (error || now !== before || data !== undefined) {
        trouble.value = error;
      }
    },
    { flush: "sync", immediate: true },
  );

  return trouble;
}
