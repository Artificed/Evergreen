# Evergreen

A subscription billing backend on AWS, built with Python 3.14, Stripe and Terraform. Stripe takes the payments, and Evergreen makes sure that each customer has the right access, even when webhooks arrive twice, arrive in the wrong order, or fail halfway.

**[Try the live demo](https://d2icg8a9q5w7h4.cloudfront.net)** without signing up. All payments are tests, and the card 4242 4242 4242 4242 works.

![Evergreen on AWS](docs/images/aws.webp)

| Part | Built with | What it does |
| --- | --- | --- |
| Page | CloudFront, AWS WAF, S3, Vue, TypeScript | Serves the page and passes `/v1` on to the API, which refuses requests that go around CloudFront |
| API | API Gateway, Lambda, FastAPI, Cognito | Checks the access token before a function runs, and takes the customer ID from the token |
| Webhooks | SQS FIFO, Lambda, DynamoDB | Handles the events of a customer one at a time, and saves the new access in a transaction |
| Events | DynamoDB Streams, EventBridge | Starts the emails, the reminders for late payments and the refunds after a change |
| Late payments | Step Functions, EventBridge Scheduler | Runs a workflow for each unpaid invoice, which waits for days and ends when the invoice is paid |
| Assistant | Amazon Bedrock, SQS FIFO | Answers questions about the bill, after Python compared the answer with the account |
| Access and secrets | IAM, KMS, Parameter Store | Gives each function its own role, limited to the table rows and Stripe keys it needs |
| Monitoring | CloudWatch, X-Ray, SNS | Keeps logs without personal data, and sends an email when an error budget runs out too fast |
| Releases | Terraform, GitHub Actions, CodeDeploy | Builds a copy of everything for each pull request, and starts a release with 10% of the traffic |

## Design decisions

- **Every event leads to a question to Stripe.** The processor doesn't trust what is inside an event, only what Stripe says at that moment. That takes extra requests to Stripe, but old, repeated and shuffled events can't change anything.
- **One transaction for each change.** DynamoDB saves the new access, the mark that the event is done and the message for the other functions together, and a version number refuses older results. Reports about all customers would be easier with PostgreSQL.
- **Lambda behind queues.** Billing is quiet until many subscriptions renew at once. The queue takes the burst and the processor works through it. With steady traffic all day, containers could be the cheaper choice.
- **A workflow for each late payment.** Step Functions remembers for 7 days what each customer already got, without a job that searches all accounts every hour.
- **No VPC.** Everything is reached through IAM, and there's no NAT gateway to pay for.
- **Two AWS accounts.** The live site has its own, and staging and the previews share the other one.
- **No stored AWS keys.** GitHub Actions logs in with OIDC, and a permissions boundary limits every role that the pipeline creates.

A smaller app could start with the webhook, the queue, the processor and the nightly comparison with Stripe.

## Demo

![The start page of the demo with a chart of a subscription, day by day](docs/images/start.png)

- Subscribe to a plan, then change it or cancel it.
- Skip a day, a week or the time until the next payment, and see what happens to the account.
- Let a payment fail and read the emails that a late customer gets.
- Send an event again, shuffle all of them, or crash the processor in the middle of one.
- Ask the AI assistant about the bill, or ask it for a refund.
- Open the operator page to see what happened to the account and how well the site works.

| A payment failed | The assistant asks for a refund |
| --- | --- |
| [![The account page after a failed payment, with the date on which the account gets read only](docs/images/late.png)](docs/images/late.png) | [![The assistant's answer to a customer who wants a payment back, with a refund that waits for approval](docs/images/assistant.png)](docs/images/assistant.png) |

## From a webhook to the access

The webhook function answers 200 after the event is stored and queued, and 500 when one of the two fails, so Stripe sends it again. While Stripe or AWS is down, the queue retries with backoff for up to 8 hours. An event that keeps failing for another reason goes to a dead-letter queue, and an operator can send it back from the operator page. A nightly job compares all accounts with Stripe and corrects what's different.

| Subscription | Access |
| --- | --- |
| In a trial, or paid | Everything in the plan |
| Set to cancel | Everything until the period ends |
| Late with a payment, for the first 7 days | Everything, with a banner and emails on day 0 and 3 |
| Late with a payment, after that | Read only, with a last email |
| Canceled, unpaid, paused or never started | The free plan |

In the demo the days follow a Stripe test clock, and the emails only show up in the inbox on the page. [Errors](docs/errors.md) follow RFC 9457, and a test tries every route with the data of another customer.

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

The goals are a 200 for 99.9% of valid webhooks, 99.5% of events applied within 60 seconds, and 99% of access checks under 200 ms. Alarms watch the burn rate of the error budgets, and [the health page](https://d2icg8a9q5w7h4.cloudfront.net/health) shows the last 30 days.

## Limits

- Stripe allows [25 requests a second](https://docs.stripe.com/rate-limits) to one endpoint, and the processor asks three of them about each event. In a big burst of renewals the queue waits for Stripe long before it waits for AWS.
- The nightly comparison takes the customers one after the other and has 10 minutes. 38 accounts on staging took 11 seconds, so thousands of customers would need several runs side by side.
- There are no yearly plans, discounts, taxes or other currencies, and the emails aren't sent for real.

## Releases

![From a pull request to the live site](docs/images/deploys.webp)

Staging and the live site get the same files, and a deploy checks their signature first. A new release takes 10% of the traffic for 5 minutes, and when it logs an error, all traffic goes back to the old one. Every night a plan of both accounts looks for changes that didn't come from Terraform.

## Repository

| Path | What's there |
| --- | --- |
| `backend/src/evergreen` | A package for each Lambda function, the billing rules in `domain`, and the code for AWS and Stripe in `adapters` |
| `backend/scripts` | Python scripts that build, release and set up the project |
| `backend/evals` | The assistant's test questions and attacks |
| `frontend` | The page and its browser tests |
| `infrastructure/bootstrap` | What an AWS account needs once: keys, secrets, and the roles of the pipeline with their limits |
| `infrastructure/environments`, `infrastructure/modules` | Preview, staging and production, all built from the same modules |
| `tests` | Smoke tests for a deployed site, and the load test |
| `tools` | Shell scripts of the pipeline |

[Setup](docs/setup.md) explains how to run it on another AWS account and GitHub repository, the [runbook](docs/runbook.md) has the steps for each alarm, and [Database](docs/database.md) lists the rows of the DynamoDB table.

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
