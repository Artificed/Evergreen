import type { Invoice, Me, SentEmail, TimelineEntry } from "@/api/queries";
import { makeMe, TOMORROW } from "@/testing/fixtures";

type State = Partial<Pick<FakeApi, "me" | "entries" | "invoices" | "emails">>;
type Answer = { status: number; body: unknown; changes?: State };

const TOKEN = { access_token: "token", token_type: "Bearer", expires_in: 900 };

export class FakeApi {
  me: Me = makeMe();
  entries: TimelineEntry[] = [];
  invoices: Invoice[] = [];
  emails: SentEmail[] = [];
  signedIn = true;
  readonly sent: { request: string; body: unknown }[] = [];
  private readonly given = new Map<string, Answer>();

  give(request: string, body: unknown, changes: State = {}) {
    this.given.set(request, { status: 200, body, changes });
  }

  refuse(request: string, code: string, status: number) {
    const body = { type: `errors.md#${code}`, title: code, request_id: "req-1" };
    this.given.set(request, { status, body });
  }

  forget() {
    this.given.clear();
  }

  answer(method: string, url: string, body: unknown): Answer {
    const request = `${method} ${new URL(url).pathname}`;
    this.sent.push({ request, body });
    const answer = this.given.get(request) ?? this.usual(request);
    Object.assign(this, answer.changes);
    return answer;
  }

  private usual(request: string): Answer {
    const page = (items: unknown[]) => ({ status: 200, body: { items, next_cursor: null } });
    switch (request) {
      case "POST /v1/session/refresh":
        return this.signedIn
          ? { status: 200, body: TOKEN }
          : { status: 401, body: { type: "errors.md#session-over" } };
      case "POST /v1/demo/session": {
        this.signedIn = true;
        const session = { customer_id: this.me.id, expires_at: TOMORROW };
        return { status: 201, body: { ...TOKEN, ...session } };
      }
      case "GET /v1/me":
        return { status: 200, body: this.me };
      case "GET /v1/timeline":
        return page(this.entries);
      case "GET /v1/invoices":
        return page(this.invoices);
      case "GET /v1/inbox":
        return page(this.emails);
      default:
        return { status: 404, body: { type: "errors.md#not-found" } };
    }
  }
}
