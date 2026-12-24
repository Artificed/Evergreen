import { queryOptions } from "@tanstack/vue-query";
import { api, read, repeatable, type Schema } from "@/api/client";
import { SLOW_POLL_MS, useAction } from "@/api/queries";

export type Question = Schema<"AssistantQuestion">;
export type Questions = Schema<"AssistantQuestions">;
export type Refund = Schema<"RefundRequest">;
export type Suggestion = Schema<"SuggestedChange">;

const QUESTIONS = ["questions"];
const ANSWER_POLL_MS = 1_000;
const OPERATOR_POLL_MS = 15_000;

export const isWaiting = ({ state }: Question) => state === "waiting";

function pollInterval({ items }: Questions) {
  if (items.some(isWaiting)) {
    return ANSWER_POLL_MS;
  }
  if (items.some(({ refund }) => refund?.state === "approved")) {
    return SLOW_POLL_MS;
  }
  return items.some(({ person }) => person && !person.answer) && OPERATOR_POLL_MS;
}

export const questionsQuery = (version: number) =>
  queryOptions({
    queryKey: [...QUESTIONS, version],
    queryFn: () => read(api.GET("/v1/assistant/questions")),
    refetchInterval: ({ state }) =>
      state.data && state.status !== "error" ? pollInterval(state.data) : SLOW_POLL_MS,
    staleTime: Number.POSITIVE_INFINITY,
  });

export const useAsk = () =>
  useAction<string, Question>(
    ({ input: text, key }) =>
      read(api.POST("/v1/assistant/questions", { body: { text }, ...repeatable(key) })),
    QUESTIONS,
  );

export const useAskPerson = () =>
  useAction<string, Question>(
    ({ input: question_id }) =>
      read(
        api.POST("/v1/assistant/questions/{question_id}/person", {
          params: { path: { question_id } },
        }),
      ),
    QUESTIONS,
  );
