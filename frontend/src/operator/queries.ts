import { infiniteQueryOptions, queryOptions, useQueryClient } from "@tanstack/vue-query";
import { useRouter } from "vue-router";
import {
  admin,
  api,
  finishLogin,
  logOut,
  read,
  repeatable,
  type Schema,
  startLogin,
} from "@/api/client";
import { isMissing } from "@/api/problem";
import {
  changeSession,
  FAST_POLL_MS,
  isBusy,
  listQuery,
  operatorQuery,
  SLOW_POLL_MS,
  useAction,
} from "@/api/queries";
import { goTo } from "@/lib/leave";

export type CustomerSummary = Schema<"CustomerSummary">;
export type CustomerDetails = Schema<"CustomerDetails">;
export type Workflow = Schema<"WorkflowState">;
export type FailedEvent = Schema<"FailedEvent">;
export type FailedEventPage = Schema<"FailedEventPage">;
export type WaitingRequest = Schema<"WaitingRequest">;
export type Queue = Schema<"DeadLetters">;

export const MAX_WAIT_MS = 240_000;
const FAILED_EVENTS = ["failed-events"];
const REQUESTS = ["requests"];

const pages = {
  initialPageParam: null as string | null,
  getNextPageParam: ({ next_cursor }: { next_cursor: string | null }) => next_cursor,
};

export const customersQuery = (search: string) =>
  infiniteQueryOptions({
    ...pages,
    queryKey: ["customers", search],
    queryFn: ({ pageParam: cursor }) =>
      read(
        admin.GET("/v1/admin/customers", { params: { query: { cursor, search: search || null } } }),
      ),
  });

export function wereJustSentBack(queue: Queue | null | undefined, now: number): boolean {
  const move = queue?.last_move;
  return move ? now - Date.parse(move.started_at) < MAX_WAIT_MS : false;
}

export const failedEventsQuery = infiniteQueryOptions({
  ...pages,
  queryKey: FAILED_EVENTS,
  queryFn: ({ pageParam: cursor }) =>
    read(admin.GET("/v1/admin/dead-letters", { params: { query: { cursor } } })),
  refetchInterval: ({ state }) =>
    wereJustSentBack(state.data?.pages[0]?.queue, Date.now()) ? FAST_POLL_MS : SLOW_POLL_MS,
});

export const requestsQuery = infiniteQueryOptions({
  ...pages,
  queryKey: REQUESTS,
  queryFn: ({ pageParam: cursor }) =>
    read(admin.GET("/v1/admin/requests", { params: { query: { cursor } } })),
  refetchInterval: SLOW_POLL_MS,
});

export const customerQuery = (id: string) =>
  queryOptions({
    queryKey: ["customer", id],
    queryFn: () =>
      read(
        admin.GET("/v1/admin/customers/{customer_id}", { params: { path: { customer_id: id } } }),
      ),
    refetchInterval: ({ state }) => {
      if (isMissing(state.error)) {
        return false;
      }
      return state.data && isBusy(state.data.account) ? FAST_POLL_MS : SLOW_POLL_MS;
    },
  });

export const customerTimelineQuery = (id: string, version: number) =>
  listQuery(`timeline-of-${id}`, version, (query) =>
    read(
      admin.GET("/v1/admin/customers/{customer_id}/timeline", {
        params: { path: { customer_id: id }, query },
      }),
    ),
  );

export const useSendBack = () =>
  useAction<void, Schema<"Redrive">>(
    ({ key }) => read(admin.POST("/v1/admin/dead-letters/redrive", repeatable(key))),
    FAILED_EVENTS,
  );

type Decision = { customer_id: string; invoice_id: string; approved: boolean; note: string };

export const useDecideRefund = () =>
  useAction<Decision, Schema<"RefundRequest">>(
    ({ input: { approved, note, ...path }, key }) =>
      read(
        admin.POST("/v1/admin/customers/{customer_id}/refunds/{invoice_id}/decision", {
          params: { path, ...repeatable(key).params },
          body: { approved, note: note || null },
        }),
      ),
    REQUESTS,
  );

export const useDecideOwnRefund = () =>
  useAction<Decision, Schema<"RefundRequest">>(
    ({ input: { approved, invoice_id }, key }) =>
      read(
        api.POST("/v1/demo/refunds/{invoice_id}/decision", {
          params: { path: { invoice_id }, ...repeatable(key).params },
          body: { approved },
        }),
      ),
    REQUESTS,
  );

type PersonAnswer = { customer_id: string; question_id: string; text: string };

export const useAnswerQuestion = () =>
  useAction<PersonAnswer, Schema<"AssistantQuestion">>(
    ({ input: { text, ...path }, key }) =>
      read(
        admin.POST("/v1/admin/customers/{customer_id}/questions/{question_id}/answer", {
          params: { path, ...repeatable(key).params },
          body: { text },
        }),
      ),
    REQUESTS,
  );

export const useAnswerOwnQuestion = () =>
  useAction<PersonAnswer, Schema<"AssistantQuestion">>(
    ({ input: { question_id, text }, key }) =>
      read(
        api.POST("/v1/demo/questions/{question_id}/answer", {
          params: { path: { question_id }, ...repeatable(key).params },
          body: { text },
        }),
      ),
    REQUESTS,
  );

export const useLogin = () => useAction<void, Schema<"NextPage">>(startLogin);

export const finishedLoginQuery = (cameBack: Schema<"LoginCode">) =>
  queryOptions({
    queryKey: ["login", cameBack.state],
    queryFn: async ({ client }) => {
      await finishLogin(cameBack);
      client.setQueryData(operatorQuery.queryKey, true);
      return true;
    },
    refetchOnReconnect: false,
    refetchOnWindowFocus: false,
    staleTime: Number.POSITIVE_INFINITY,
  });

export function useLogOut() {
  const client = useQueryClient();
  const router = useRouter();
  return useAction<void, void>(async () => {
    const logoutPage = await logOut();
    await router.push("/operator");
    changeSession(client, operatorQuery, false);
    goTo(logoutPage);
  });
}
