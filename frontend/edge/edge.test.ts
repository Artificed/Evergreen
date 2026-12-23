import { describe, expect, it } from "vitest";
import headers from "../security-headers.json" with { type: "json" };
import pageAddress from "./page-address.js?raw";
import pageHeaders from "./page-headers.js?raw";
import visitorAddress from "./visitor-address.js?raw";

type Values = Record<string, { value: string }>;

function run<Result>(source: string, event: object, known: object = {}): Result {
  const load = new Function("headers", `${source}\nreturn handler;`);
  return load(known)(event);
}

describe("the address of a file", () => {
  const ask = (uri: string) => run<{ uri: string }>(pageAddress, { request: { uri } }).uri;

  it.each(["/", "/account", "/account/", "/account/plan", "/v1.0/account", "/nothing/here"])(
    "leads from %s to the page",
    (uri) => {
      expect(ask(uri)).toBe("/index.html");
    },
  );

  it.each(["/assets/index-BiKO-52t.js", "/favicon.svg", "/index.html", "/.env"])(
    "leaves %s as it is",
    (uri) => {
      expect(ask(uri)).toBe(uri);
    },
  );
});

describe("the headers of the page", () => {
  it("adds each one and replaces what the storage sent", () => {
    const sent: Values = {
      "content-type": { value: "text/html" },
      "x-frame-options": { value: "ALLOWALL" },
    };

    const answer = run<{ statusCode: number; headers: Values }>(
      pageHeaders,
      { response: { statusCode: 200, headers: sent } },
      headers,
    );

    const expected = Object.entries(headers).map(([name, value]) => [name.toLowerCase(), value]);
    expect(answer.statusCode).toBe(200);
    expect(
      Object.fromEntries(Object.entries(answer.headers).map(([name, { value }]) => [name, value])),
    ).toEqual({ "content-type": "text/html", ...Object.fromEntries(expected) });
  });
});

describe("the address of the visitor", () => {
  it("comes from the connection and not from the visitor", () => {
    const request = {
      uri: "/v1/demo/session",
      headers: {
        authorization: { value: "Bearer a" },
        "x-visitor-address": { value: "192.0.2.9" },
      },
    };

    const passedOn = run<{ uri: string; headers: Values }>(visitorAddress, {
      request,
      viewer: { ip: "2001:db8::1" },
    });

    expect(passedOn).toEqual({
      uri: "/v1/demo/session",
      headers: {
        authorization: { value: "Bearer a" },
        "x-visitor-address": { value: "2001:db8::1" },
      },
    });
  });
});
