import { computed, onMounted, onUnmounted } from "vue";

type Action = { isPending: boolean; isSuccess: boolean; reset: () => void };

export function useLeaving(action: Action) {
  const comeBack = ({ persisted }: PageTransitionEvent) => {
    if (persisted) {
      action.reset();
    }
  };
  onMounted(() => window.addEventListener("pageshow", comeBack));
  onUnmounted(() => window.removeEventListener("pageshow", comeBack));

  return computed(() => action.isPending || action.isSuccess);
}
