import { onMounted, onUnmounted, ref } from "vue";

export function useRoom(element: Readonly<{ value: HTMLElement | null }>) {
  const room = ref(0);
  const measure = () => {
    room.value = element.value?.clientWidth ?? 0;
  };
  const resized = new ResizeObserver(measure);
  onMounted(() => {
    measure();
    if (element.value) {
      resized.observe(element.value);
    }
  });
  onUnmounted(() => resized.disconnect());
  return room;
}
