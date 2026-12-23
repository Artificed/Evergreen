import { shallowRef, watch } from "vue";
import type { Query } from "@/api/queries";

export function useLastLoaded<Data>({ state }: { readonly state: Query<Data> }): Query<Data> {
  const last = shallowRef(state.data);

  watch(
    () => state.data,
    (data) => {
      last.value = data ?? last.value;
    },
    { flush: "sync" },
  );

  return {
    get data() {
      return last.value;
    },
    get error() {
      return state.error;
    },
    get isFetching() {
      return state.isFetching;
    },
    refetch: () => state.refetch(),
  };
}
