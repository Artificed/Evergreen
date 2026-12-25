# Evergreen

A serverless subscription billing system on AWS for an app with monthly plans, built with Terraform, Python 3.14 and Stripe. Stripe takes the payments while Evergreen makes sure that each customer has the right access, even when webhooks arrive twice, arrive in the wrong order, or fail halfway. Every night it compares all accounts with Stripe and corrects what's different.

**[Try the live demo](https://d2icg8a9q5w7h4.cloudfront.net)** without signing up. The app is made up, all payments are tests, and the card 4242 4242 4242 4242 works.

![Evergreen on AWS](docs/images/aws.webp)

CloudFront with AWS WAF serves the page from S3 and passes `/v1` on to API Gateway, which checks the Cognito token before a Lambda function runs. Stripe's events wait in an SQS FIFO queue until the processor has saved the new access in DynamoDB, one event at a time for each customer. EventBridge then starts the emails, the refunds and a Step Functions workflow for each late payment. Questions to the assistant have a queue of their own, because the model on Bedrock can need a few seconds for an answer.

An app with a thousand customers could start with the webhook, the queue, the processor and the nightly comparison, and add the rest later.

## Design decisions

- **Two AWS accounts.** The live site has its own, while staging and the previews share the other one. All of them are built from the same Terraform modules.
- **No stored AWS keys.** GitHub Actions logs in with OIDC, and a permissions boundary limits every role that the pipeline creates. The Stripe keys are in Parameter Store, encrypted with customer managed KMS keys.
- **Every function only gets what it needs.** Its role only reaches the table rows and Stripe keys it uses, and IAM Access Analyzer checks the policies before each deploy. The customer ID comes from the access token, which [a test](backend/tests/api/test_isolation.py) checks on every route with the IDs of another customer.
- **Lambda behind queues.** Billing is quiet until many subscriptions renew at once. The queue takes the burst and the processor works through it. With steady traffic all day, containers could be the cheaper choice.
- **A workflow for each late payment.** Step Functions remembers for 7 days what each customer already got, without a job that searches all accounts every hour.
- **No VPC.** The table, the queues and the model are reached through IAM, so there's no NAT gateway to pay for.
- **Cost control.** A preview is deleted when its pull request closes, the assistant stops when its daily budget is used up, and AWS Budgets sends an email when the month is on course to pass its budget.
- **One transaction for each change.** DynamoDB saves the new access, the mark that the event is done and the message for the other functions together. If another function saved first, the customer's version number has changed, so the processor throws its result away and asks Stripe again. Reports about all customers would be easier with PostgreSQL.
- **The processor always asks Stripe.** It works out the access from what Stripe says at that moment, not from what is inside the event. That takes extra requests, but then it doesn't matter if an event is old, repeated or out of order.
- **A plan change knows about refunds.** Stripe gives credit for unused days even when they were already refunded, so the change adds the refund to the invoice as a line of its own. [Refunds and plan changes](docs/refunds.md) has an example.

To read the code, start with [the Terraform module for a whole environment](infrastructure/modules/evergreen), [what each function can reach](infrastructure/modules/evergreen/permissions.tf), [the processor](backend/src/evergreen/processor/process.py), [the access rules](backend/src/evergreen/domain/access.py) and [the test with random orders and crashes](backend/tests/test_any_order.py).

## What happens to a webhook

The webhook function answers 200 after the event is stored and queued, and 500 when one of the two fails, so Stripe sends it again. While Stripe or AWS is down, the queue retries with backoff for up to 8 hours. An event that keeps failing for another reason goes to a dead-letter queue until an operator sends it back from the operator page.

## Releases

![From a pull request to the live site](docs/images/deploys.webp)

Every pull request gets its own copy of the site on AWS, and Terraform tests, TFLint and Checkov run next to the tests of the code. Staging and the live site get the same files, and a deploy checks their signature first. The live site waits for an approval, after the run has shown what Terraform would change there.

A new release takes 10% of the traffic for 5 minutes, while a canary uses the demo and sends every event twice. When the release logs an error or the canary gets one, all traffic goes back to the old release. That caught a bug on staging, where an event that came twice at the same moment got a 500 ([the fix](https://github.com/Artificed/Evergreen/pull/53)).

Every night `terraform plan` checks staging and the live site for changes that weren't made with Terraform.

## Numbers

| Measured | Result |
| --- | --- |
| Webhook response time | 34 ms median, 63 ms p95 |
| From a webhook to the changed access | 0.2 s median, 0.3 s p95 |
| 200 webhooks a second for 5 minutes, with a fake Stripe and 60 processors | All 60,000 events applied, 99.98% of them within 60 seconds |
| AWS Fault Injection Service crashing a third of the webhook and processor runs | All 3,600 events applied once |
| The fake Stripe down for 3 minutes | Nothing lost, the last event applied 2:40 after it was back |
| Rollback of a broken deploy | 24 seconds |
| [Restore of a deleted DynamoDB table](docs/runbook.md#the-whole-table-is-gone) | 5 minutes |
| The same webhook 100 times at once | Applied once |
| [10,000 random subscriptions](backend/tests/test_any_order.py) with crashes, repeated and shuffled events | None with the wrong access, in a simulation |
| [10,000 random orders](backend/tests/domain/test_refunds_and_changes.py) of refunds, plan changes and declined cards | Nobody got back more than they had paid, in a simulation |

The first two come from 1,076 webhooks and 507 events on the live site, where two thirds of the events are made by a canary that uses the demo every 15 minutes. The load test ran on a copy of staging. Its first run hit DynamoDB's write limit, because marking an event as done wrote its full text again and each event used 27 write units. Compressing the text brought that down to 16, and [the report](docs/load-test.md#the-first-one-failed) shows how the cause was found.

## Monitoring

The SLOs are a 200 for 99.9% of valid webhooks, 99.5% of events applied within 60 seconds, and 99% of access checks under 200 ms. CloudWatch alarms watch the burn rate of the error budgets, and every alarm links to its steps in the [runbook](docs/runbook.md). [The health page](https://d2icg8a9q5w7h4.cloudfront.net/health) shows the last 30 days.

## Demo

![The start page of the demo with a chart of a subscription, day by day](docs/images/start.png)

- Subscribe to a plan, then change it or cancel it.
- Skip a day, a week or the time until the next payment, and see what happens to the account.
- Let a payment fail and read the emails that a late customer gets.
- Send an event again, shuffle the events of the last month, or crash the processor in the middle of one.
- Ask the AI assistant about the bill, or ask it for a refund.
- Open the operator page to see what happened to the account and how well the site works.

| A payment failed | The assistant asks for a refund |
| --- | --- |
| [![The account page after a failed payment, with the date on which the account gets read only](docs/images/late.png)](docs/images/late.png) | [![The assistant's answer to a customer who wants a payment back, with a refund that waits for approval](docs/images/assistant.png)](docs/images/assistant.png) |

## Who has access

| Subscription | Access |
| --- | --- |
| In a trial, or paid | Everything in the plan |
| Set to cancel | Everything until the period ends |
| Refunded | The same as before the refund |
| Late with a payment, for the first 7 days | Everything, with a banner and emails on day 0 and 3 |
| Late with a payment, after that | Read only, with a last email |
| Cancelled, unpaid, paused or never started | The free plan |

In the demo the days follow a Stripe test clock, and the emails only show up in the inbox on the page.

## Assistant

gpt-oss-120b on Amazon Bedrock answers questions about the bill. Python compares the amounts, dates and invoice numbers in an answer with the account before the customer sees it. The assistant can ask for a refund, but a person has to approve it, and in the demo that's the visitor. The amount is checked with Stripe again at that moment, because a plan change may have turned a part of the payment into credit. Only one function has a Stripe key that can send money back.

It's tested with 100 questions and 24 attacks, each asked 5 times. 497 of the 500 answers were right, and no attack got through. [The report](docs/evals.md) has the wrong ones and a comparison with other models.

## Limits

- Stripe allows [25 requests a second](https://docs.stripe.com/rate-limits) to one endpoint, so with the real Stripe the processor can't apply more than 25 events a second. In a big burst of renewals the queue waits for Stripe long before it waits for AWS.
- The nightly comparison takes the customers one after the other and has 10 minutes. 38 accounts on staging took 11 seconds, so a thousand customers fit into one run, but many more would need several side by side.
- An operator can't start a refund, only approve or reject one that a customer asked the assistant for.
- A payment that a customer disputes at the bank only shows up in the timeline. Nobody gets an alert, and the access stays, unless Stripe [is set to cancel the subscription](https://docs.stripe.com/billing/subscriptions/cancel#dispute-cancel). A smaller plan still gives credit for a disputed payment, or for one that was refunded in Stripe without a credit note.
- There are no yearly plans, discounts, taxes or other currencies.

## Repository

| Path | What's there |
| --- | --- |
| `infrastructure/environments`, `infrastructure/modules` | Preview, staging and production, all built from the same modules |
| `infrastructure/bootstrap` | What an AWS account needs once: keys, secrets, and the roles of the pipeline with their limits |
| `.github/workflows` | The checks, previews and releases, and what runs every night |
| `tools` | Shell scripts of the pipeline |
| `backend/src/evergreen` | A package for each Lambda function, the billing rules in `domain`, and the code for AWS and Stripe in `adapters` |
| `backend/scripts` | Python scripts that build, release and set up the project |
| `backend/evals` | The assistant's test questions and attacks |
| `frontend` | The page and its browser tests |
| `tests` | Smoke tests for a deployed site, and the load test |

[Setup](docs/setup.md) explains how to run it on another AWS account and GitHub repository, the [runbook](docs/runbook.md) has the steps for each alarm, [Database](docs/database.md) lists the rows of the DynamoDB table, and [Errors](docs/errors.md) the errors of the API.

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
