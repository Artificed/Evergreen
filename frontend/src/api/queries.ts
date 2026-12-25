import {
  MutationCache,
  QueryCache,
  QueryClient,
  type QueryKey,
  queryOptions,
  useMutation,
  useQueryClient,
} from "@tanstack/vue-query";
import { computed, onScopeDispose, reactive } from "vue";
import { useRouter } from "vue-router";
import {
  api,
  demo,
  operator,
  read,
  repeatable,
  type Schema,
  type Session,
  startDemo,
} from "@/api/client";
import { isSignedOut, isTemporary } from "@/api/problem";
import { rememberNavigation } from "@/lib/use-focus-on-navigation";

export type Me = Schema<"Me">;
export type Invoice = Schema<"SavedInvoice">;
export type TimelineEntry = Schema<"TimelineEntry">;
export type SentEmail = Schema<"SentEmail">;
export type Skip = Schema<"Skip">;
export type PlanRequest = Schema<"PlanRequest">;
export type ChangePreview = Schema<"ChangePreview">;
export type Experiment = Schema<"ExperimentState">;
export type ExperimentKind = Schema<"ExperimentKind">;

export type Query<Data> = {
  readonly data: Data | undefined;
  readonly error: Error | null;
  readonly isFetching: boolean;
  readonly refetch: () => unknown;
};

export type PolledQuery<Data> = Query<Data> & { readonly failureCount: number };

export type PagedQuery = {
  readonly data: { readonly pages: readonly unknown[] } | undefined;
  readonly error: Error | null;
  readonly fetchNextPage: () => unknown;
  readonly hasNextPage: boolean;
  readonly isFetchingNextPage: boolean;
  readonly isFetchNextPageError: boolean;
};

const PAGE_SIZE = 100;
const MAX_PAGES = 10;
export const FAST_POLL_MS = 2_000;
export const SLOW_POLL_MS = 10_000;
const FAST_POLL_FOR_MS = 120_000;

let pollFastUntil = Date.now() + FAST_POLL_FOR_MS;

function pollFast() {
  pollFastUntil = Date.now() + FAST_POLL_FOR_MS;
}

const retry = (failures: number, error: Error) => failures < 2 && isTemporary(error);

const pollAfterError = ({ state }: { state: { status: string } }) =>
  state.status === "error" && SLOW_POLL_MS;

const SESSION = "session";

const sessionQuery = (name: string, { restore }: Session) =>
  queryOptions({
    queryKey: [SESSION, name],
    queryFn: restore,
    refetchInterval: pollAfterError,
    staleTime: Number.POSITIVE_INFINITY,
  });

export const demoQuery = sessionQuery("demo", demo);
export const operatorQuery = sessionQuery("operator", operator);

export function changeSession(
  client: QueryClient,
  { queryKey }: typeof demoQuery,
  isOpen: boolean,
) {
  client.removeQueries({ predicate: ({ queryKey: [name] }) => name !== SESSION });
  client.setQueryData(queryKey, isOpen);
}

function closeSessions(client: QueryClient) {
  const sessions = [
    [demoQuery, demo],
    [operatorQuery, operator],
  ] as const;
  for (const [query, session] of sessions) {
    if (client.getQueryData(query.queryKey) && !session.isOpen()) {
      changeSession(client, query, false);
    }
  }
}

export const isRunning = (experiment: Experiment | null) =>
  experiment !== null && experiment.handled < experiment.sent;

export const isBusy = ({ experiment, moving_to }: Me) =>
  moving_to !== null || isRunning(experiment);

export const meQuery = queryOptions({
  queryKey: ["me"],
  queryFn: () => read(api.GET("/v1/me")),
  refetchInterval: ({ state }) =>
    (state.data && isBusy(state.data)) || Date.now() < pollFastUntil ? FAST_POLL_MS : SLOW_POLL_MS,
});

type Page<Item> = { items: readonly Item[]; next_cursor: string | null };
type Position = { limit: number; cursor?: string };

async function everyPage<Item>(load: (position: Position) => Promise<Page<Item>>): Promise<Item[]> {
  const items: Item[] = [];
  let position: Position = { limit: PAGE_SIZE };
  for (let page = 0; page < MAX_PAGES; page += 1) {
    const { items: more, next_cursor } = await load(position);
    items.push(...more);
    if (!next_cursor) {
      break;
    }
    position = { limit: PAGE_SIZE, cursor: next_cursor };
  }
  return items;
}

export const listQuery = <Item>(
  name: string,
  version: number,
  load: (position: Position) => Promise<Page<Item>>,
) =>
  queryOptions({
    queryKey: [name, version],
    queryFn: () => everyPage(load),
    refetchInterval: pollAfterError,
    staleTime: Number.POSITIVE_INFINITY,
  });

export const timelineQuery = (version: number) =>
  listQuery("timeline", version, (query) => read(api.GET("/v1/timeline", { params: { query } })));

export const invoicesQuery = (version: number) =>
  listQuery("invoices", version, (query) => read(api.GET("/v1/invoices", { params: { query } })));

export const inboxQuery = (version: number) =>
  listQuery("inbox", version, (query) => read(api.GET("/v1/inbox", { params: { query } })));

export function makeQueryClient(): QueryClient {
  const onError = (error: Error) => {
    if (isSignedOut(error)) {
      closeSessions(client);
    }
  };
  const always = { networkMode: "always", retry, shallow: true } as const;
  const client = new QueryClient({
    defaultOptions: { queries: { ...always, refetchOnReconnect: true }, mutations: always },
    queryCache: new QueryCache({ onError }),
    mutationCache: new MutationCache({ onError }),
  });
  window.addEventListener("storage", () => {
    closeSessions(client);
    if (client.getQueryData(demoQuery.queryKey) === false) {
      client.invalidateQueries({ queryKey: demoQuery.queryKey });
    }
  });
  return client;
}

type Request<Input> = { input: Input; key: string };
type OnAnswer<Output> = (output: Output) => void;

export function useAction<Input, Output>(
  run: (request: Request<Input>) => Promise<Output>,
  changes: QueryKey = meQuery.queryKey,
) {
  const client = useQueryClient();
  let isHere = true;
  onScopeDispose(() => {
    isHere = false;
  });
  const { data, error, isPending, isSuccess, mutate, reset, variables } = useMutation({
    mutationFn: run,
    onSuccess: (output, { onAnswer }: Request<Input> & { onAnswer?: OnAnswer<Output> }) => {
      pollFast();
      if (isHere) {
        onAnswer?.(output);
      }
      return client.invalidateQueries({ queryKey: changes });
    },
  });
  const start = (input: Input, onAnswer?: OnAnswer<Output>) =>
    mutate({ input, key: crypto.randomUUID(), ...(onAnswer && { onAnswer }) });
  const running = computed(() => (isPending.value ? variables.value?.input : undefined));
  return reactive({ data, error, isPending, isSuccess, reset, running, start });
}

export function useStartDemo(onStarted: () => void) {
  const client = useQueryClient();
  const router = useRouter();
  return useAction<void, void>(async ({ key }) => {
    await startDemo(key);
    rememberNavigation(router);
    onStarted();
    changeSession(client, demoQuery, true);
  });
}

export const useSkip = () =>
  useAction(({ input, key }: Request<Skip>) =>
    read(api.POST("/v1/demo/time", { body: { skip: input }, ...repeatable(key) })),
  );

export const useFailPayment = () =>
  useAction<void, Schema<"FailPaymentResult">>(({ key }) =>
    read(api.POST("/v1/demo/fail-payment", repeatable(key))),
  );

export const useExperiment = () =>
  useAction(({ input, key }: Request<ExperimentKind>) =>
    read(api.POST(`/v1/demo/${input}`, repeatable(key))),
  );

export const useCheckout = () =>
  useAction(({ input, key }: Request<PlanRequest>) =>
    read(api.POST("/v1/checkout", { body: input, ...repeatable(key) })),
  );

export const usePortal = () =>
  useAction<void, Schema<"Portal">>(() => read(api.POST("/v1/portal")));

export const usePreview = () =>
  useAction(({ input }: Request<PlanRequest>) =>
    read(api.POST("/v1/subscription/preview", { body: input })),
  );

export const useChangePlan = () =>
  useAction(({ input, key }: Request<ChangePreview>) =>
    read(
      api.POST("/v1/subscription/change", { body: { preview_id: input.id }, ...repeatable(key) }),
    ),
  );

export const useCancel = () =>
  useAction<void, Schema<"CancelResult">>(({ key }) =>
    read(api.POST("/v1/subscription/cancel", repeatable(key))),
  );

export const useResume = () =>
  useAction<void, Schema<"CancelResult">>(({ key }) =>
    read(api.POST("/v1/subscription/resume", repeatable(key))),
  );
