import { computed, ref, watchEffect } from "vue";
import { isChatOpen } from "@/assistant/chat";
import { isWaiting, type Question } from "@/assistant/queries";
import { storage } from "@/lib/storage";

const SEEN = "answers-seen";

function countUpdates(question: Question) {
  const { person, refund } = question;
  const updates = [
    !isWaiting(question),
    person?.answer,
    refund?.decided_at,
    refund?.state === "refunded",
  ];
  return updates.filter(Boolean).length;
}

export function useUnseen(questions: () => readonly Question[] | undefined) {
  const seen = ref(Number(storage("localStorage")?.getItem(SEEN) ?? 0));
  const all = computed(() =>
    questions()?.reduce((count, question) => count + countUpdates(question), 0),
  );

  watchEffect(() => {
    if (all.value !== undefined && (isChatOpen.value || all.value < seen.value)) {
      seen.value = all.value;
      storage("localStorage")?.setItem(SEEN, String(all.value));
    }
  });

  return computed(() => Math.max(0, (all.value ?? 0) - seen.value));
}
