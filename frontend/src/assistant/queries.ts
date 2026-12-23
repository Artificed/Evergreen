import { queryOptions } from "@tanstack/vue-query";
import { api, read, repeatable, type Schema } from "@/api/client";
import { SOMETIMES, useAction } from "@/api/queries";

export type Question = Schema<"AssistantQuestion">;
export type Questions = Schema<"AssistantQuestions">;
export type Refund = Schema<"RefundRequest">;
export type Suggestion = Schema<"SuggestedChange">;

const QUESTIONS = ["questions"];
const WHILE_IT_THINKS = 1_000;
const WHILE_A_PERSON_THINKS = 15_000;

export const isWaiting = ({ state }: Question) => state === "waiting";

function nextLook({ items }: Questions) {
  if (items.some(isWaiting)) {
    return WHILE_IT_THINKS;
  }
  if (items.some(({ refund }) => refund?.state === "approved")) {
    return SOMETIMES;
  }
  return items.some(({ person }) => person && !person.answer) && WHILE_A_PERSON_THINKS;
}

export const questionsQuery = (version: number) =>
  queryOptions({
    queryKey: [...QUESTIONS, version],
    queryFn: () => read(api.GET("/v1/assistant/questions")),
    refetchInterval: ({ state }) =>
      state.data && state.status !== "error" ? nextLook(state.data) : SOMETIMES,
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
