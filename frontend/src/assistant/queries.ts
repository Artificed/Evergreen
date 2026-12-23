import { queryOptions } from "@tanstack/vue-query";
import { api, read, repeatable, type Schema } from "@/api/client";
import { SOMETIMES, useAction } from "@/api/queries";

export type Question = Schema<"AssistantQuestion">;
export type Questions = Schema<"AssistantQuestions">;
export type Suggestion = Schema<"SuggestedChange">;

const QUESTIONS = ["questions"];
const WHILE_IT_THINKS = 1_000;

export const isWaiting = ({ state }: Question) => state === "waiting";

export const questionsQuery = (version: number) =>
  queryOptions({
    queryKey: [...QUESTIONS, version],
    queryFn: () => read(api.GET("/v1/assistant/questions")),
    refetchInterval: ({ state }) =>
      state.data && state.status !== "error"
        ? state.data.items.some(isWaiting) && WHILE_IT_THINKS
        : SOMETIMES,
    staleTime: Number.POSITIVE_INFINITY,
  });

export const useAsk = () =>
  useAction<string, Question>(
    ({ input: text, key }) =>
      read(api.POST("/v1/assistant/questions", { body: { text }, ...repeatable(key) })),
    QUESTIONS,
  );
