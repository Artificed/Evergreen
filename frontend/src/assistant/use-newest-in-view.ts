import { onScopeDispose, type Ref, watch } from "vue";
import { isChatOpen } from "@/assistant/chat";

export function useNewestInView(
  box: Readonly<Ref<HTMLElement | null>>,
  newestId: () => string | undefined,
) {
  let newest: HTMLElement | null = null;
  let place: number | null = null;

  const resized = new ResizeObserver(() => {
    if (box.value && newest && (place === null || place === box.value.scrollTop)) {
      box.value.scrollTop = newest.offsetTop;
      place = box.value.scrollTop;
    }
  });

  function follow() {
    resized.disconnect();
    newest = box.value?.querySelector<HTMLElement>("[role=log] > :last-child") ?? null;
    place = null;
    if (newest) {
      resized.observe(newest);
    }
  }

  watch([box, newestId, isChatOpen], follow, { flush: "post" });
  onScopeDispose(() => resized.disconnect());
}
