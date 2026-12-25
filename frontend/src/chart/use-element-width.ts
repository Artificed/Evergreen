import { onMounted, onUnmounted, ref } from "vue";

export function useElementWidth(element: Readonly<{ value: HTMLElement | null }>) {
  const width = ref(0);
  const measure = () => {
    width.value = element.value?.clientWidth ?? 0;
  };
  const resized = new ResizeObserver(measure);
  onMounted(() => {
    measure();
    if (element.value) {
      resized.observe(element.value);
    }
  });
  onUnmounted(() => resized.disconnect());
  return width;
}
