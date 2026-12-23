import { onUnmounted, ref, watch } from "vue";

const SHORTEST = 700;
const PER_DAY = 45;
const LONGEST = 2_600;
const ON_THE_WAY = 12_000;
const MOST_OF_THE_WAY = 0.7;

export type Way = { begins: number; today: number; movingTo: number | null };

const ease = (progress: number) => 1 - (1 - progress) ** 3;

const wantsNoMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function glide(from: number, to: number, lasts: number, show: (day: number) => void) {
  let started: number | null = null;
  let frame = requestAnimationFrame(function step(time) {
    started ??= time;
    const progress = Math.min((time - started) / lasts, 1);
    show(from + (to - from) * ease(progress));
    if (progress < 1) {
      frame = requestAnimationFrame(step);
    }
  });
  return () => cancelAnimationFrame(frame);
}

function planGlide(from: number, today: number, movingTo: number | null) {
  if (movingTo === null) {
    const days = Math.abs(today - from);
    return { to: today, lasts: Math.min(LONGEST, SHORTEST + days * PER_DAY) };
  }
  const nearly = today + (movingTo - today) * MOST_OF_THE_WAY;
  return { to: Math.max(from, nearly), lasts: ON_THE_WAY };
}

export function useShownDay(way: () => Way) {
  const shown = ref(way().begins);
  let stop = () => {};

  watch(
    [() => way().today, () => way().movingTo],
    ([today, movingTo]) => {
      stop();
      const { to, lasts } = planGlide(shown.value, today, movingTo);
      if (wantsNoMotion()) {
        shown.value = today;
      } else if (to !== shown.value) {
        stop = glide(shown.value, to, lasts, (day) => {
          shown.value = day;
        });
      }
    },
    { immediate: true },
  );
  onUnmounted(() => stop());

  return shown;
}
