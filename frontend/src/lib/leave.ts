import { computed, onMounted, onUnmounted } from "vue";

type Action = { isPending: boolean; isSuccess: boolean; reset: () => void };

export const goTo = (address: string) => window.location.assign(address);
export const reload = () => window.location.reload();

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
