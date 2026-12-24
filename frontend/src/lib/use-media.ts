import { onScopeDispose, ref } from "vue";

export function useMedia(query: string) {
  const media = matchMedia(query);
  const matches = ref(media.matches);
  const look = () => {
    matches.value = media.matches;
  };
  media.addEventListener("change", look);
  onScopeDispose(() => media.removeEventListener("change", look));
  return matches;
}
