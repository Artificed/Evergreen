import createClient from "openapi-fetch";
import { Problem } from "@/api/problem";
import type { components, paths } from "@/api/schema";
import { demoVisit, operatorVisit, type Visit } from "@/api/visit";

export type Schema<Name extends keyof components["schemas"]> = components["schemas"][Name];

type Answer<Data> = { data?: Data; error?: unknown; response: Response };

const LONGEST_READ = 10_000;
const LONGEST_CHANGE = 35_000;

async function send(request: Request): Promise<Response> {
  const limit = request.method === "GET" ? LONGEST_READ : LONGEST_CHANGE;
  try {
    return await fetch(request, { signal: AbortSignal.timeout(limit) });
  } catch (cause) {
    throw new Problem(0, undefined, { cause });
  }
}

const open = createClient<paths>({ baseUrl: location.origin, fetch: send });

function makeSession(
  name: string,
  visit: Visit,
  askForToken: () => Promise<Answer<Schema<"AccessToken">>>,
) {
  let token: string | null = null;
  let restoring: Promise<boolean> | null = null;

  const end = () => {
    token = null;
    visit.forget();
  };

  async function alone<Result>(run: () => Promise<Result>): Promise<Result> {
    const signal = AbortSignal.timeout(LONGEST_CHANGE);
    try {
      return await navigator.locks.request(name, { signal }, run);
    } catch (cause) {
      throw signal.aborted ? new Problem(0, undefined, { cause }) : cause;
    }
  }

  async function refresh(): Promise<boolean> {
    if (!visit.ends()) {
      end();
      return false;
    }
    const { data, error, response } = await askForToken();
    if (data) {
      token = data.access_token;
      return true;
    }
    if (response.status !== 401) {
      throw new Problem(response.status, error);
    }
    end();
    return false;
  }

  function restore(): Promise<boolean> {
    restoring ??= (visit.ends() ? alone(refresh) : refresh()).finally(() => {
      restoring = null;
    });
    return restoring;
  }

  window.addEventListener("storage", () => {
    if (!visit.ends()) {
      token = null;
    }
  });

  const sendWithToken = (request: Request) => {
    if (token) {
      request.headers.set("Authorization", `Bearer ${token}`);
    }
    return send(request);
  };

  return {
    alone,
    end,
    restore,
    isOpen: () => token !== null,
    start: (newToken: string, ends: string) => {
      token = newToken;
      visit.remember(ends);
    },
    send: async (request: Request) => {
      const again = request.clone();
      const response = await sendWithToken(request);
      return response.status === 401 && (await restore()) ? sendWithToken(again) : response;
    },
  };
}

export type Session = ReturnType<typeof makeSession>;

export const demo = makeSession("demo", demoVisit, () => open.POST("/v1/session/refresh"));

export const operator = makeSession("operator", operatorVisit, () =>
  open.POST("/v1/session/operator/refresh"),
);

export const api = createClient<paths>({ baseUrl: location.origin, fetch: demo.send });

export const admin = createClient<paths>({
  baseUrl: location.origin,
  fetch: (request) => (operator.isOpen() ? operator : demo).send(request),
});

export async function read<Data>(call: Promise<Answer<Data>>): Promise<Data> {
  const { data, error, response } = await call;
  if (!response.ok || data === undefined) {
    const problem = new Problem(response.status, error);
    if (problem.code === "account-gone") {
      demo.end();
    }
    throw problem;
  }
  return data;
}

export const repeatable = (key: string) => ({ params: { header: { "Idempotency-Key": key } } });

export async function startDemo(key: string): Promise<void> {
  const { access_token, expires_at } = await read(open.POST("/v1/demo/session", repeatable(key)));
  demo.start(access_token, expires_at);
}

export const startLogin = () => read(open.POST("/v1/session/operator/start"));

export async function finishLogin(cameBack: Schema<"LoginCode">): Promise<void> {
  const { access_token, expires_at } = await read(
    open.POST("/v1/session/operator", { body: cameBack }),
  );
  operator.start(access_token, expires_at);
}

export const logOut = () =>
  operator.alone(async () => {
    const { url } = await read(open.DELETE("/v1/session/operator"));
    operator.end();
    return url;
  });
