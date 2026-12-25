import { ref } from "vue";
import { type Router, useRouter } from "vue-router";

export const CHAT = "#chat";

export const isChatOpen = ref(false);

const hasChat = (path: string) => path.startsWith("/account");

export const withChat = (path: string) => ({
  path,
  hash: isChatOpen.value && hasChat(path) ? CHAT : "",
});

export function watchChat(router: Router) {
  router.afterEach(({ hash, path }) => {
    if (hasChat(path)) {
      isChatOpen.value = hash === CHAT;
    }
  });
}

export function useChat() {
  const router = useRouter();
  return {
    open: () => router.push({ hash: CHAT, state: { closesWithBack: true } }),
    close: () => {
      isChatOpen.value = false;
      if (router.options.history.state.closesWithBack) {
        router.back();
      } else {
        router.replace({ hash: "" });
      }
    },
  };
}
