import { onUnmounted, ref } from "vue";

const TICK = 10_000;

export function useNow() {
  const now = ref(Date.now());
  const clock = setInterval(() => {
    now.value = Date.now();
  }, TICK);
  onUnmounted(() => clearInterval(clock));
  return now;
}
