import { computed, ref, shallowRef, watch } from "vue";
import { type LocationQuery, useRoute, useRouter } from "vue-router";
import type { Me } from "@/api/queries";

type News = { text: string; late: string | null; isOver: (me: Me) => boolean };

const PATIENCE = 30_000;
const SLOW = "Stripe needs longer than usual. This page changes as soon as its message arrives.";
const STILL_OPEN =
  "The payment hasn't come in yet. If this card was declined too, try another one.";

const soon = (text: string) => `${text}. This page changes by itself in a moment.`;

const untilNextMessage = (text: string, { version }: Me): News => ({
  text: soon(text),
  late: SLOW,
  isOver: (me) => me.version !== version,
});

function newsFromStripe({ card, checkout }: LocationQuery, me: Me): News | null {
  if (checkout === "done" && me.plan === "free") {
    return untilNextMessage("Stripe is confirming your payment", me);
  }
  if (card !== "new") {
    return null;
  }
  return me.banner
    ? {
        text: soon("Stripe is charging your new card"),
        late: STILL_OPEN,
        isOver: ({ banner }) => banner === null,
      }
    : { text: "Stripe saved your new card.", late: null, isOver: () => false };
}

export function useNews(me: () => Me) {
  const { path, query } = useRoute();
  const router = useRouter();
  const latest = shallowRef(newsFromStripe(query, me()));
  const isSlow = ref(false);
  const waiting = computed(() => (latest.value?.isOver(me()) ? null : latest.value));

  if (Object.keys(query).length > 0) {
    router.replace(path);
  }

  watch(
    waiting,
    (news, _, onCleanup) => {
      isSlow.value = false;
      if (news) {
        const patience = setTimeout(() => {
          isSlow.value = true;
        }, PATIENCE);
        onCleanup(() => clearTimeout(patience));
      }
    },
    { immediate: true },
  );

  return {
    news: computed(() => (isSlow.value ? waiting.value?.late : waiting.value?.text) ?? null),
    waitFor: (text: string) => {
      latest.value = untilNextMessage(text, me());
    },
  };
}
