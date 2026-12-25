import { onUnmounted, ref, watch } from "vue";

const MIN_DURATION_MS = 700;
const MS_PER_DAY = 45;
const MAX_DURATION_MS = 2_600;
const WAITING_DURATION_MS = 12_000;
const WAITING_PROGRESS = 0.7;

type Options = { begins: number; today: number; movingTo: number | null };

const ease = (progress: number) => 1 - (1 - progress) ** 3;

const prefersReducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function animate(from: number, to: number, duration: number, show: (day: number) => void) {
  let started: number | null = null;
  let frame = requestAnimationFrame(function step(time) {
    started ??= time;
    const progress = Math.min((time - started) / duration, 1);
    show(from + (to - from) * ease(progress));
    if (progress < 1) {
      frame = requestAnimationFrame(step);
    }
  });
  return () => cancelAnimationFrame(frame);
}

function planAnimation(from: number, today: number, movingTo: number | null) {
  if (movingTo === null) {
    const days = Math.abs(today - from);
    return { to: today, duration: Math.min(MAX_DURATION_MS, MIN_DURATION_MS + days * MS_PER_DAY) };
  }
  const nearly = today + (movingTo - today) * WAITING_PROGRESS;
  return { to: Math.max(from, nearly), duration: WAITING_DURATION_MS };
}

export function useShownDay(options: () => Options) {
  const shown = ref(options().begins);
  let stop = () => {};

  watch(
    [() => options().today, () => options().movingTo],
    ([today, movingTo]) => {
      stop();
      const { to, duration } = planAnimation(shown.value, today, movingTo);
      if (prefersReducedMotion()) {
        shown.value = today;
      } else if (to !== shown.value) {
        stop = animate(shown.value, to, duration, (day) => {
          shown.value = day;
        });
      }
    },
    { immediate: true },
  );
  onUnmounted(() => stop());

  return shown;
}
