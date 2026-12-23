import { delay } from "msw";
import { HttpResponse, http } from "msw/http";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { admin, api, demo, finishLogin, logOut, operator, read, startDemo } from "@/api/client";
import { demoVisit, operatorVisit } from "@/api/visit";
import { LOGOUT_PAGE } from "@/testing/fake-api";
import { makeMe, TOMORROW } from "@/testing/fixtures";
import { server } from "@/testing/server";

const OVER = { type: "errors.md#session-over", title: "The session is over" };
const CAME_BACK = { code: "code-1", state: "state-1" };

let tokens = 0;
let refreshes: string[] = [];
let sent: (string | null)[] = [];

const newToken = (owner: string) => {
  tokens += 1;
  return { access_token: `${owner}-${tokens}`, token_type: "Bearer", expires_in: 900 };
};

const refresh = (path: string, owner: string) =>
  http.post(`*${path}`, () => {
    refreshes.push(owner);
    return HttpResponse.json(newToken(owner));
  });

const signedOut = (path: string) =>
  http.post(`*${path}`, () => HttpResponse.json(OVER, { status: 401 }));

const newestOf = (owners: string[], answer: object) => (request: Request) => {
  const token = request.headers.get("Authorization");
  sent.push(token);
  return owners.some((owner) => token === `Bearer ${owner}-${tokens}`)
    ? HttpResponse.json(answer)
    : HttpResponse.json({ message: "Unauthorized" }, { status: 401 });
};

beforeEach(async () => {
  demo.end();
  operator.end();
  demoVisit.remember(TOMORROW);
  [tokens, refreshes, sent] = [0, [], []];
  server.resetHandlers(
    refresh("/v1/session/refresh", "demo"),
    refresh("/v1/session/operator/refresh", "operator"),
    http.post("*/v1/demo/session", ({ request }) => {
      sent.push(request.headers.get("Idempotency-Key"));
      const session = { customer_id: "cus-1", expires_at: TOMORROW };
      return HttpResponse.json({ ...newToken("demo"), ...session }, { status: 201 });
    }),
    http.post("*/v1/session/operator", async ({ request }) => {
      expect(await request.json()).toEqual(CAME_BACK);
      return HttpResponse.json({ ...newToken("operator"), expires_at: TOMORROW });
    }),
    http.delete("*/v1/session/operator", () => HttpResponse.json({ url: LOGOUT_PAGE })),
    http.get("*/v1/me", ({ request }) => newestOf(["demo"], makeMe())(request)),
    http.get("*/v1/admin/customers", ({ request }) =>
      newestOf(["demo", "operator"], { items: [], next_cursor: null })(request),
    ),
  );
});

afterEach(() => vi.restoreAllMocks());

function giveUpSoon() {
  const timeout = AbortSignal.timeout.bind(AbortSignal);
  return vi.spyOn(AbortSignal, "timeout").mockImplementation(() => timeout(10));
}

describe("the login of a demo", () => {
  it("starts with a key, so a second try doesn't make a second account", async () => {
    await startDemo("key-1");
    await read(api.GET("/v1/me"));
    expect(sent).toEqual(["key-1", "Bearer demo-1"]);
  });

  it("gets a new token when the old one is too old, and asks again", async () => {
    await startDemo("key-1");
    newToken("demo");
    const me = await read(api.GET("/v1/me"));
    expect(me.id).toBe("cus-1");
    expect(sent.slice(1)).toEqual(["Bearer demo-1", "Bearer demo-3"]);
  });

  it("refreshes once for requests that run at the same time", async () => {
    await Promise.all([1, 2, 3].map(() => read(api.GET("/v1/me"))));
    expect(refreshes).toEqual(["demo"]);
  });

  it("gives up when the refresh token is too old", async () => {
    server.use(signedOut("/v1/session/refresh"));
    expect(await demo.restore()).toBe(false);
    expect(demoVisit.ends()).toBeNull();
    await expect(read(api.GET("/v1/me"))).rejects.toMatchObject({ code: "login-needed" });
  });

  it("isn't asked for when it never existed", async () => {
    localStorage.clear();
    expect(await demo.restore()).toBe(false);
    expect(refreshes).toEqual([]);
  });

  it("stays when the API has a problem", async () => {
    await startDemo("key-1");
    server.use(http.post("*/v1/session/refresh", () => HttpResponse.text("", { status: 503 })));
    await expect(demo.restore()).rejects.toMatchObject({ code: "server-error", status: 503 });
    expect(demo.isOpen()).toBe(true);
  });

  it("is over when the account is gone", async () => {
    await startDemo("key-1");
    const gone = { type: "errors.md#account-gone" };
    server.use(http.get("*/v1/me", () => HttpResponse.json(gone, { status: 410 })));
    await expect(read(api.GET("/v1/me"))).rejects.toMatchObject({ code: "account-gone" });
    expect(demo.isOpen()).toBe(false);
    expect(demoVisit.ends()).toBeNull();
  });

  it("ends when another tab finds out that it's over", async () => {
    await startDemo("key-1");
    const hearFromOtherTab = () => window.dispatchEvent(new StorageEvent("storage"));
    hearFromOtherTab();
    expect(demo.isOpen()).toBe(true);
    demoVisit.forget();
    hearFromOtherTab();
    expect(demo.isOpen()).toBe(false);
  });

  it("doesn't wait forever for another tab", async () => {
    const { promise: aMoment, resolve } = Promise.withResolvers<void>();
    const otherTab = navigator.locks.request("demo", () => aMoment);
    giveUpSoon();
    await expect(demo.restore()).rejects.toMatchObject({ code: "offline" });
    resolve();
    await otherTab;
    expect(await demo.restore()).toBe(true);
  });
});

describe("the login of an operator", () => {
  it("is only used for the operator's routes", async () => {
    await startDemo("key-1");
    await finishLogin(CAME_BACK);
    await read(admin.GET("/v1/admin/customers"));
    await read(api.GET("/v1/me"));
    expect(sent.slice(1)).toEqual(["Bearer operator-2", "Bearer demo-1", "Bearer demo-3"]);
  });

  it("comes back after a reload", async () => {
    operatorVisit.remember(TOMORROW);
    expect(await operator.restore()).toBe(true);
    await read(admin.GET("/v1/admin/customers"));
    expect(refreshes).toEqual(["operator"]);
    expect(sent).toEqual(["Bearer operator-1"]);
  });

  it("isn't replaced by the demo while it gets a new token", async () => {
    await startDemo("key-1");
    await finishLogin(CAME_BACK);
    newToken("operator");
    await Promise.all([1, 2].map(() => read(admin.GET("/v1/admin/customers"))));
    expect(refreshes).toEqual(["operator"]);
    expect(sent.slice(1)).toEqual([
      "Bearer operator-2",
      "Bearer operator-2",
      "Bearer operator-4",
      "Bearer operator-4",
    ]);
  });

  it("leaves the demo alone when it ends", async () => {
    await startDemo("key-1");
    await finishLogin(CAME_BACK);
    expect(await logOut()).toBe(LOGOUT_PAGE);
    expect(operator.isOpen()).toBe(false);
    expect(operatorVisit.ends()).toBeNull();
    expect(demo.isOpen()).toBe(true);
  });

  it("also ends when a new token is on its way", async () => {
    await finishLogin(CAME_BACK);
    const { promise: aMoment, resolve } = Promise.withResolvers<void>();
    const answers: string[] = [];
    server.use(
      http.post("*/v1/session/operator/refresh", async () => {
        await aMoment;
        answers.push("a new token");
        return HttpResponse.json(newToken("operator"));
      }),
      http.delete("*/v1/session/operator", () => {
        answers.push("logged out");
        return HttpResponse.json({ url: LOGOUT_PAGE });
      }),
    );
    const restoring = operator.restore();
    const loggingOut = logOut();
    setTimeout(resolve, 50);
    await Promise.all([restoring, loggingOut]);
    expect(answers).toEqual(["a new token", "logged out"]);
    expect(operator.isOpen()).toBe(false);
  });

  it("gets no new token after the logout that it waited for", async () => {
    await finishLogin(CAME_BACK);
    const [, isOpen] = await Promise.all([logOut(), operator.restore()]);
    expect(isOpen).toBe(false);
    expect(refreshes).toEqual([]);
  });

  it("isn't over when logging out didn't work", async () => {
    await finishLogin(CAME_BACK);
    server.use(http.delete("*/v1/session/operator", () => HttpResponse.error()));
    await expect(logOut()).rejects.toMatchObject({ code: "offline" });
    server.use(http.delete("*/v1/session/operator", () => HttpResponse.json({}, { status: 500 })));
    await expect(logOut()).rejects.toMatchObject({ code: "server-error" });
    expect(operator.isOpen()).toBe(true);
  });
});

it("says when there is no connection", async () => {
  server.use(http.get("*/v1/me", () => HttpResponse.error()));
  await expect(read(api.GET("/v1/me"))).rejects.toMatchObject({ code: "offline", status: 0 });
});

it.each([
  ["to load something", 10_000, () => api.GET("/v1/me")],
  ["when something changes", 35_000, () => api.POST("/v1/portal")],
])("doesn't wait forever for an answer %s", async (_, longest, ask) => {
  await startDemo("key-1");
  server.use(http.all("*/v1/*", () => delay("infinite")));
  const limit = giveUpSoon();
  await expect(read<unknown>(ask())).rejects.toMatchObject({ code: "offline" });
  expect(limit).toHaveBeenCalledExactlyOnceWith(longest);
});
