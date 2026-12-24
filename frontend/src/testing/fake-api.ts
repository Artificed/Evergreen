import type { Invoice, Me, SentEmail, TimelineEntry } from "@/api/queries";
import type { Question } from "@/assistant/queries";
import type { SiteHealth } from "@/health/queries";
import type {
  CustomerSummary,
  FailedEvent,
  Queue,
  WaitingRequest,
  Workflow,
} from "@/operator/queries";
import { CLOCK_ID, makeMe, STRIPE_ID, summaryOf, TOMORROW } from "@/testing/fixtures";
import { UNMEASURED } from "@/testing/health";

type Tools = "answer" | "forget" | "give" | "hold" | "refuse" | "sent" | "wait";
type State = Partial<Omit<FakeApi, Tools>>;
type Answer = { status: number; body: unknown; changes?: State };

const MAX_QUESTIONS = 10;
const DEMO = "demo-token";
const OPERATOR = "operator-token";
const PUBLIC = /^\/v1\/(health|session|demo\/session)/;
const FOR_OPERATORS = /^\/v1\/admin\//;
export const LOGIN_PAGE = "https://login.example/oauth2/authorize?state=state-1";
export const LOGOUT_PAGE = "https://login.example/logout?client_id=client-1";

const refusal = (status: number, code: string) => ({
  status,
  body: { type: `errors.md#${code}`, title: code, request_id: "req-1" },
});

const tokenOf = (token: string) => ({ access_token: token, token_type: "Bearer", expires_in: 900 });

const withoutAccounts = (health: SiteHealth): SiteHealth => ({
  ...health,
  comparison: health.comparison && { ...health.comparison, accounts: [] },
});

export class FakeApi {
  me: Me = makeMe();
  entries: TimelineEntry[] = [];
  invoices: Invoice[] = [];
  emails: SentEmail[] = [];
  others: CustomerSummary[] = [];
  failed: FailedEvent[] = [];
  queue: Queue = { waiting: 0, last_move: null };
  workflows: Workflow[] = [];
  questions: Question[] = [];
  requests: WaitingRequest[] = [];
  health: SiteHealth = UNMEASURED;
  signedIn = true;
  isOperator = false;
  readonly sent: { request: string; body: unknown }[] = [];
  private readonly given = new Map<string, Answer>();
  private readonly held = new Map<string, Promise<void>>();

  give(request: string, body: unknown, changes: State = {}) {
    this.given.set(request, { status: 200, body, changes });
  }

  refuse(request: string, code: string, status: number) {
    this.given.set(request, refusal(status, code));
  }

  forget() {
    this.given.clear();
  }

  hold(request: string): () => void {
    const { promise, resolve } = Promise.withResolvers<void>();
    this.held.set(request, promise);
    return resolve;
  }

  wait(method: string, url: string) {
    return this.held.get(`${method} ${new URL(url).pathname}`);
  }

  answer(method: string, url: string, body: unknown, login: string | null): Answer {
    const { pathname, searchParams } = new URL(url);
    const request = `${method} ${pathname}`;
    this.sent.push({ request, body });
    const byOperator = login === `Bearer ${OPERATOR}` && this.isOperator;
    const byVisitor = login === `Bearer ${DEMO}` && this.signedIn;
    const mayAsk =
      PUBLIC.test(pathname) || byVisitor || (byOperator && FOR_OPERATORS.test(pathname));
    const usual = () =>
      mayAsk
        ? this.usual(request, searchParams, byOperator)
        : { status: 401, body: { message: "Unauthorized" } };
    const answer = this.given.get(request) ?? usual();
    Object.assign(this, answer.changes);
    return answer;
  }

  private usual(request: string, query: URLSearchParams, byOperator: boolean): Answer {
    const page = (items: unknown[], more = {}) => {
      const from = Number(query.get("cursor") ?? 0);
      const to = from + Number(query.get("limit") ?? 20);
      const next_cursor = to < items.length ? String(to) : null;
      return { status: 200, body: { items: items.slice(from, to), next_cursor, ...more } };
    };
    switch (request) {
      case "POST /v1/session/refresh":
        return this.signedIn ? { status: 200, body: tokenOf(DEMO) } : refusal(401, "session-over");
      case "POST /v1/demo/session": {
        const body = { ...tokenOf(DEMO), customer_id: this.me.id, expires_at: TOMORROW };
        return { status: 201, body, changes: { signedIn: true } };
      }
      case "POST /v1/session/operator/start":
        return { status: 200, body: { url: LOGIN_PAGE } };
      case "POST /v1/session/operator": {
        const body = { ...tokenOf(OPERATOR), expires_at: TOMORROW };
        return { status: 200, body, changes: { isOperator: true } };
      }
      case "POST /v1/session/operator/refresh":
        return this.isOperator
          ? { status: 200, body: tokenOf(OPERATOR) }
          : refusal(401, "session-over");
      case "DELETE /v1/session/operator":
        return { status: 200, body: { url: LOGOUT_PAGE }, changes: { isOperator: false } };
      case "GET /v1/me":
        return { status: 200, body: this.me };
      case "GET /v1/timeline":
      case `GET /v1/admin/customers/${this.me.id}/timeline`:
        return page(this.entries);
      case "GET /v1/invoices":
        return page(this.invoices);
      case "GET /v1/inbox":
        return page(this.emails);
      case "GET /v1/admin/customers":
        return page(this.customers(query.get("search"), byOperator));
      case `GET /v1/admin/customers/${this.me.id}`: {
        const ids = { stripe_id: STRIPE_ID, clock_id: CLOCK_ID };
        const { created_at } = summaryOf(this.me);
        const { me: account, workflows } = this;
        return { status: 200, body: { ...ids, account, created_at, workflows } };
      }
      case "GET /v1/assistant/questions": {
        const { questions: items } = this;
        return { status: 200, body: { items, left: MAX_QUESTIONS - items.length } };
      }
      case "GET /v1/health":
        return { status: 200, body: withoutAccounts(this.health) };
      case "GET /v1/admin/health":
        return { status: 200, body: this.health };
      case "GET /v1/admin/requests":
        return page(this.requests);
      case "GET /v1/admin/dead-letters":
        return page(this.failed, { queue: byOperator ? this.queue : null });
      default:
        return refusal(
          404,
          request.startsWith("GET /v1/admin/customers/") ? "customer-not-found" : "not-found",
        );
    }
  }

  private customers(search: string | null, byOperator: boolean): CustomerSummary[] {
    const all = [summaryOf(this.me), ...(byOperator ? this.others : [])];
    return search
      ? all.filter(({ id, stripe_id, clock_id }) => [id, stripe_id, clock_id].includes(search))
      : all;
  }
}
