import { onMounted } from "vue";
import { type Router, START_LOCATION, useRouter } from "vue-router";

export type Heading = Pick<HTMLElement, "focus">;

const moved = new WeakSet<Router>();

export function rememberMove(router: Router) {
  moved.add(router);
}

export function watchMoves(router: Router) {
  router.afterEach((_, from) => {
    if (from !== START_LOCATION) {
      rememberMove(router);
    }
  });
}

export function useArrival(heading: Readonly<{ value: Heading | null }>) {
  const router = useRouter();
  onMounted(() => {
    if (moved.has(router)) {
      heading.value?.focus({ preventScroll: true });
    }
  });
}
