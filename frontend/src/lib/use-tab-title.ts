import { watchEffect } from "vue";

export function useTabTitle(title: () => string) {
  watchEffect(() => {
    document.title = title();
  });
}
