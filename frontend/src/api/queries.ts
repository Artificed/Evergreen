import {
  keepPreviousData,
  MutationCache,
  QueryCache,
  QueryClient,
  queryOptions,
  useMutation,
  useQueryClient,
} from "@tanstack/vue-query";
import { computed, reactive } from "vue";
import { useRouter } from "vue-router";
import { api, demo, read, repeatable, type Schema, startDemo } from "@/api/client";
import { isSignedOut, isTemporary } from "@/api/problem";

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
  readonly refetch: () => unknown;
};

const PAGE_SIZE = 100;
const MOST_PAGES = 10;
const OFTEN = 2_000;
const SOMETIMES = 10_000;
const EAGER_FOR = 120_000;

let eagerUntil = Date.now() + EAGER_FOR;

function expectNews() {
  eagerUntil = Date.now() + EAGER_FOR;
}

const retry = (failures: number, error: Error) => failures < 2 && isTemporary(error);

const SESSION = "session";

export const demoQuery = queryOptions({
  queryKey: [SESSION],
  queryFn: demo.restore,
  staleTime: Number.POSITIVE_INFINITY,
});

function changeSession(client: QueryClient, isOpen: boolean) {
  client.removeQueries({ predicate: ({ queryKey: [name] }) => name !== SESSION });
  client.setQueryData(demoQuery.queryKey, isOpen);
}

function closeSession(client: QueryClient) {
  if (client.getQueryData(demoQuery.queryKey) && !demo.isOpen()) {
    changeSession(client, false);
  }
}

export const isRunning = (experiment: Experiment | null) =>
  experiment !== null && experiment.handled < experiment.sent;

const isBusy = ({ experiment, moving_to }: Me) => moving_to !== null || isRunning(experiment);

export const meQuery = queryOptions({
  queryKey: ["me"],
  queryFn: () => read(api.GET("/v1/me")),
  refetchInterval: ({ state }) =>
    (state.data && isBusy(state.data)) || Date.now() < eagerUntil ? OFTEN : SOMETIMES,
});

type Page<Item> = { items: readonly Item[]; next_cursor: string | null };
type Position = { limit: number; cursor?: string };

async function everyPage<Item>(load: (position: Position) => Promise<Page<Item>>): Promise<Item[]> {
  const items: Item[] = [];
  let position: Position = { limit: PAGE_SIZE };
  for (let page = 0; page < MOST_PAGES; page += 1) {
    const { items: more, next_cursor } = await load(position);
    items.push(...more);
    if (!next_cursor) {
      break;
    }
    position = { limit: PAGE_SIZE, cursor: next_cursor };
  }
  return items;
}

const listQuery = <Item>(
  name: string,
  version: number,
  load: (position: Position) => Promise<Page<Item>>,
) =>
  queryOptions({
    queryKey: [name, version],
    queryFn: () => everyPage(load),
    placeholderData: keepPreviousData,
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
      closeSession(client);
    }
  };
  const client = new QueryClient({
    defaultOptions: { queries: { retry, shallow: true }, mutations: { retry, shallow: true } },
    queryCache: new QueryCache({ onError }),
    mutationCache: new MutationCache({ onError }),
  });
  window.addEventListener("storage", () => closeSession(client));
  return client;
}

type Request<Input> = { input: Input; key: string };

function useAction<Input, Output>(run: (request: Request<Input>) => Promise<Output>) {
  const client = useQueryClient();
  const { data, error, isPending, isSuccess, mutate, reset, variables } = useMutation({
    mutationFn: run,
    onSuccess: () => {
      expectNews();
      return client.invalidateQueries({ queryKey: meQuery.queryKey });
    },
  });
  const start = (input: Input, onSuccess?: (output: Output) => void) =>
    mutate({ input, key: crypto.randomUUID() }, onSuccess ? { onSuccess } : {});
  const running = computed(() => (isPending.value ? variables.value?.input : undefined));
  return reactive({ data, error, isPending, isSuccess, reset, running, start });
}

export function useStartDemo() {
  const client = useQueryClient();
  const router = useRouter();
  return useAction<void, void>(async ({ key }) => {
    await startDemo(key);
    changeSession(client, true);
    await router.push("/account");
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
