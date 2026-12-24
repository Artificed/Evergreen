import { sleep } from "k6";
import crypto from "k6/crypto";
import { scenario } from "k6/execution";
import http from "k6/http";
import { Counter } from "k6/metrics";

const RATE = Number(__ENV.RATE);
const SECONDS = Number(__ENV.SECONDS);
const MOST_TRIES = 10;
const LONGEST_WAIT_SECONDS = 20;
const SENT_TWICE = 100;

const events = JSON.parse(open("./events.json")).map((event) =>
  JSON.stringify(event, null, 2).replaceAll('"{{now}}"', "{{now}}"),
);

const shoppers = Math.floor((RATE * SECONDS) / events.length);

const accepted = new Counter("accepted");
const lost = new Counter("lost");

export const options = {
  discardResponseBodies: true,
  scenarios: {
    webhooks: {
      executor: "constant-arrival-rate",
      rate: RATE,
      timeUnit: "1s",
      duration: `${SECONDS}s`,
      preAllocatedVUs: Math.max(200, 2 * RATE),
      maxVUs: Math.max(200, 5 * RATE),
      gracefulStop: "180s",
    },
  },
  summaryTrendStats: ["med", "p(95)", "p(99)", "max"],
  thresholds: {
    dropped_iterations: ["count<1"],
    lost: ["count<1"],
    ...(__ENV.FAULT === "nothing" && {
      http_req_duration: ["p(95)<500"],
      http_req_failed: ["rate<0.001"],
    }),
  },
};

function write(number) {
  const shopper = Math.floor(number / events.length);
  const kind = (number + shopper) % events.length;
  const code = `drill${__ENV.RUN}x${shopper}`;
  return events[kind]
    .replaceAll("{{event}}", `${code}x${kind}`)
    .replaceAll("{{shopper}}", code)
    .replaceAll("{{now}}", String(Math.floor(Date.now() / 1000)));
}

function send(body) {
  const now = Math.floor(Date.now() / 1000);
  const signature = crypto.hmac("sha256", __ENV.WEBHOOK_SECRET, `${now}.${body}`, "hex");
  return http.post(__ENV.WEBHOOK_URL, body, {
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Stripe-Signature": `t=${now},v1=${signature}`,
      "User-Agent": "evergreen-drill",
    },
    timeout: "30s",
  });
}

export default function () {
  const number = scenario.iterationInTest;
  if (number >= shoppers * events.length) {
    return;
  }
  const body = write(number);
  for (let tries = 1; tries <= MOST_TRIES; tries += 1) {
    if (send(body).status === 200) {
      accepted.add(1);
      if (number % SENT_TWICE === 0) {
        send(body);
      }
      return;
    }
    sleep(Math.min(5 * tries, LONGEST_WAIT_SECONDS));
  }
  lost.add(1);
}

export function handleSummary({ metrics }) {
  const count = (name) => metrics[name]?.values.count ?? 0;
  const { med, "p(95)": p95, "p(99)": p99, max } = metrics.http_req_duration.values;
  const summary = {
    accepted: count("accepted"),
    failed: metrics.http_req_failed.values.passes,
    lost: count("lost") + count("dropped_iterations"),
    milliseconds: { median: med, p95, p99, longest: max },
    rate: RATE,
    requests: count("http_reqs"),
    seconds: SECONDS,
  };
  const text = `${JSON.stringify(summary, null, 2)}\n`;
  return { stdout: text, [__ENV.SUMMARY]: text };
}
