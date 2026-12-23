import { delay } from "msw";
import { HttpResponse, http } from "msw/http";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, demo, read, startDemo } from "@/api/client";
import { demoVisit } from "@/api/visit";
import { makeMe, TOMORROW } from "@/testing/fixtures";
import { server } from "@/testing/server";

const OVER = { type: "errors.md#session-over", title: "The session is over" };

let tokens = 0;
let refreshes = 0;
let sent: (string | null)[] = [];

const newToken = () => {
  tokens += 1;
  return { access_token: `demo-${tokens}`, token_type: "Bearer", expires_in: 900 };
};

beforeEach(() => {
  demo.end();
  demoVisit.remember(TOMORROW);
  [tokens, refreshes, sent] = [0, 0, []];
  server.resetHandlers(
    http.post("*/v1/session/refresh", () => {
      refreshes += 1;
      return HttpResponse.json(newToken());
    }),
    http.post("*/v1/demo/session", ({ request }) => {
      sent.push(request.headers.get("Idempotency-Key"));
      const session = { customer_id: "cus-1", expires_at: TOMORROW };
      return HttpResponse.json({ ...newToken(), ...session }, { status: 201 });
    }),
    http.get("*/v1/me", ({ request }) => {
      const token = request.headers.get("Authorization");
      sent.push(token);
      return token === `Bearer demo-${tokens}`
        ? HttpResponse.json(makeMe())
        : HttpResponse.json({ message: "Unauthorized" }, { status: 401 });
    }),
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
    newToken();
    const me = await read(api.GET("/v1/me"));
    expect(me.id).toBe("cus-1");
    expect(sent.slice(1)).toEqual(["Bearer demo-1", "Bearer demo-3"]);
  });

  it("refreshes once for requests that run at the same time", async () => {
    await Promise.all([1, 2, 3].map(() => read(api.GET("/v1/me"))));
    expect(refreshes).toBe(1);
  });

  it("gives up when the refresh token is too old", async () => {
    server.use(http.post("*/v1/session/refresh", () => HttpResponse.json(OVER, { status: 401 })));
    expect(await demo.restore()).toBe(false);
    expect(demoVisit.ends()).toBeNull();
    await expect(read(api.GET("/v1/me"))).rejects.toMatchObject({ code: "login-needed" });
  });

  it("isn't asked for when it never existed", async () => {
    localStorage.clear();
    expect(await demo.restore()).toBe(false);
    expect(refreshes).toBe(0);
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

it("says when there is no connection", async () => {
  server.use(http.get("*/v1/me", () => HttpResponse.error()));
  await expect(read(api.GET("/v1/me"))).rejects.toMatchObject({ code: "offline", status: 0 });
});

it("doesn't wait forever for an answer", async () => {
  server.use(http.get("*/v1/me", () => delay("infinite")));
  const limit = giveUpSoon();
  await expect(read(api.GET("/v1/me"))).rejects.toMatchObject({ code: "offline" });
  expect(limit).toHaveBeenCalledWith(35_000);
});
