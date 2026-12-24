# Evergreen

The billing side of a small SaaS app, built with Python on AWS Lambda, Stripe, a page in Vue and TypeScript, and Terraform for everything on AWS. Stripe takes the payments, and Evergreen makes sure that each customer has the right access, even when webhooks arrive twice, arrive in the wrong order, or fail halfway.

**[Try the live demo](https://d2icg8a9q5w7h4.cloudfront.net)** without signing up. All payments are tests, and the card 4242 4242 4242 4242 works.

![The start page of the demo with a chart of a subscription, day by day](.github/images/start.png)

## What to try

- Subscribe to a plan, then change it or cancel it.
- Skip a day, a week or the time until the next payment, and see what happens to the account.
- Let a payment fail and read the emails that a late customer gets.
- Send an event again, shuffle all of them, or crash the processor in the middle of one.
- Ask the AI assistant about the bill, or ask it for a refund.
- Open the operator page to see what happened to the account and how well the site works.

| A payment failed | The assistant asks for a refund |
| --- | --- |
| [![The account page after a failed payment, with the date on which the account gets read only](.github/images/late.png)](.github/images/late.png) | [![The assistant's answer to a customer who wants a payment back, with a refund that waits for approval](.github/images/assistant.png)](.github/images/assistant.png) |

## Webhooks

```text
Stripe
  -> webhook        checks the signature and stores the event
  -> SQS FIFO       one event at a time for each customer
  -> processor      asks Stripe for the latest subscription and works out the access
  -> DynamoDB       saves the access and a message in one transaction
  -> EventBridge    starts the emails, the reminders for late payments and the refunds
```

The processor doesn't trust what is inside an event, only what Stripe says at that moment. An event is marked as done in the same transaction that saves its result, and a version number refuses older results, so duplicates and a wrong order don't change anything.

The webhook function answers 200 after the event is stored and queued, and 500 when one of the two fails, so Stripe sends it again. While Stripe or AWS is down, the queue retries with backoff for up to 8 hours. After 5 other errors an event goes to a dead-letter queue, and an operator can send it back from the operator page.

A nightly job compares all accounts with Stripe and corrects what's different.

## Access

| Subscription | Access |
| --- | --- |
| In a trial, or paid | Everything in the plan |
| Set to cancel | Everything until the period ends |
| Late with a payment, for the first 7 days | Everything, with a banner |
| Late with a payment, after that | Read only |
| Canceled, unpaid, paused or never started | The free plan |

A Step Functions workflow for each unpaid invoice writes the emails on day 0, 3 and 7 and stops when the payment succeeds. In the demo the days follow a Stripe test clock, and the emails only show up in the inbox on the page.

The customer ID always comes from the login token, and a test asks for another customer's data on every route. [Errors](docs/errors.md) follow RFC 9457.

## Assistant

gpt-oss-120b on Amazon Bedrock answers questions about the bill. Python compares the amounts, dates and invoice numbers in an answer with the account before the customer sees it. The assistant can ask for a refund, but a person has to approve it, and only one function has a Stripe key that can send money back.

It's tested with 95 questions and 24 attacks, each asked 6 times. 9 of the 570 answers were wrong, and no attack got through. [The report](docs/evals.md) has the wrong answers and a comparison with other models.

## Numbers

| Measured | Result |
| --- | --- |
| Webhook response time | 34 ms median, 63 ms p95 |
| From a webhook to the changed access | 0.2 s median, 0.3 s p95 |
| 200 webhooks a second for 5 minutes | All 60,000 events applied, 99.98% of them within 60 seconds |
| The same webhook 100 times at once | Applied once |
| 10,000 random subscriptions with repeated and shuffled events | 0 wrong, with a simulated Stripe and an in-memory store |
| Stripe down for 3 minutes | Nothing lost, the last event applied 2:40 after Stripe was back |
| Rollback of a broken deploy | 24 seconds |
| Restore of a deleted database | 5 minutes, and 9 on the first try because the guide missed a step |

The first two are from the live site, where two thirds of the events come from a canary that uses the demo every 15 minutes. The load test ran on a copy of staging with a fake Stripe, a higher rate limit and 60 processors, while the live site has 2. The first run failed, and [this was the reason](docs/load-test.md#the-first-one-failed).

The goals are a 200 for 99.9% of valid webhooks, 99.5% of events applied within 60 seconds, and 99% of access checks under 200 ms. Alarms watch the burn rate of the error budgets, and [the health page](https://d2icg8a9q5w7h4.cloudfront.net/operator/health) shows the last 30 days.

## Deploys

```text
pull request     checks -> preview on AWS -> smoke and browser tests
merge to main    one signed build -> staging -> approval -> production
```

A new release gets 10% of the traffic for 5 minutes. When it logs an error, all traffic goes back to the old one. GitHub Actions logs in to AWS with OIDC, and each environment has its own role.

## Development

Docker is the only thing to install. The API needs AWS, so the page connects to a deployed environment:

```sh
API_URL=https://d2icg8a9q5w7h4.cloudfront.net docker compose up page
```

| Command | What it does |
| --- | --- |
| `docker compose run --rm checks` | Linter, types and tests of the backend |
| `docker compose run --rm page-checks` | The same for the page, and its build |
| `docker compose run --rm page-browser` | Playwright in Chromium, WebKit and Firefox |
| `docker compose run --rm histories` | The 10,000 random subscriptions |
| `docker compose up api` | The API's docs on http://127.0.0.1:8000/docs |

[Setup](docs/setup.md) explains how to run it on another AWS account and GitHub repository, and the [runbook](docs/runbook.md) has the steps for each alarm.

Not included: yearly plans, discounts, taxes, other currencies and sending the emails for real.
