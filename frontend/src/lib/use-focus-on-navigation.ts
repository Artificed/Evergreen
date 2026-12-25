import { onMounted } from "vue";
import { type Router, START_LOCATION, useRouter } from "vue-router";

export type Heading = Pick<HTMLElement, "focus">;

const navigated = new WeakSet<Router>();

export function rememberNavigation(router: Router) {
  navigated.add(router);
}

export function watchNavigation(router: Router) {
  router.afterEach((_, from) => {
    if (from !== START_LOCATION) {
      rememberNavigation(router);
    }
  });
}

export function useFocusOnNavigation(heading: Readonly<{ value: Heading | null }>) {
  const router = useRouter();
  onMounted(() => {
    if (navigated.has(router)) {
      heading.value?.focus({ preventScroll: true });
    }
  });
}
