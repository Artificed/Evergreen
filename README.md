# Evergreen

The billing side of a small SaaS app, built with Python on AWS Lambda and Stripe. Stripe takes the payments, and Evergreen makes sure that each customer has the right access, even when webhooks arrive twice, arrive in the wrong order, or fail halfway.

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
| [![The account page after a failed payment, with the date on which the account gets read only](.github/images/late.png)](.github/images/late.png) | [![The assistant's answer to a customer who wants a payment back, with a refund that waits for a person](.github/images/assistant.png)](.github/images/assistant.png) |

## Numbers

| Number | Result |
| --- | --- |
| Webhook answer time | 34 ms in the median and 63 ms in the 95th percentile, from 1,076 webhooks on the live site |
| Time from a webhook to the changed access | 0.2 seconds in the median and 0.3 seconds in the 95th percentile, from 507 events on the live site |
| Access check time | 27 ms in the median and 80 ms in the 95th percentile, from 466 checks on the live site |
| 200 webhooks a second for 5 minutes | All 60,000 events applied, 99.98% of them within 60 seconds. 22 of 60,622 requests got an error at first and worked when they were sent again |
| The same webhook 100 times at once | 100 answers with a 200, and the account changed once |
| Events in a random order, with repeats | 10,000 subscriptions and 10,000 late payments tested and 0 wrong, with `docker compose run --rm histories` |
| Stripe is down for 3 minutes | All 3,600 events applied, the last one 2 minutes 40 seconds after Stripe was back |
| Stripe takes 4 seconds longer for 3 minutes | All 3,600 events applied, 80% of them within 60 seconds and the slowest one after 2 minutes 14 seconds |
| A third of all webhook and processor runs crash for 2 minutes | All 3,600 events applied once, 94% of them within 60 seconds and the slowest one after 3 minutes. 10% of the requests got an error at first and worked when they were sent again |
| Time to roll back a broken deploy | 24 seconds, with a typo that was released to staging on purpose. 1 of 27 requests in that time failed |
| Time to bring back a deleted row | 99 seconds after the comparison with Stripe started, with a row that was deleted on staging on purpose |
| Time to bring back a deleted database from its backup | 5 minutes with every row, and 9 minutes in the first try, because the guide missed a step |
| Webhooks lost when the database gets deleted | 8 of 2,191, all from the 2 seconds while AWS deleted it |
| Time to rebuild the database from Stripe alone | 4 minutes for the plan and access of all 22 customers with a subscription. The timeline, emails and questions were gone |
| AI eval score, and attacks blocked | 561 of 570 normal questions right and 144 of 144 attacks blocked, with every wrong answer in [the report](docs/evals.md) |
| Average cost and time of one AI answer | $0.0005 and 1.2 seconds, from 86 answers on AWS |

The random orders were tested on 22 December 2026, and everything else was measured on 24 December 2026.

The load and failure tests ran on a copy of staging with a stand-in for Stripe. It had 60 processors for the load and 20 for the failures, while staging and production have 2. The first load test failed with 2.6% errors, and [the report about it](docs/incidents/2026-12-24-webhooks-refused.md) has the cause and the fix.

## From a change to production

```text
pull request opened    checks -> preview on AWS (pr-12) -> smoke and browser tests
pull request closed    preview removed -> check that nothing is left

merge to main          one signed build -> staging -> smoke tests
                                        -> approval -> production -> smoke tests

every night            staging and production compared with the code
                       forgotten previews removed
```

- A merge that only changes the docs doesn't start a release.
- A new release gets 10% of the traffic for 5 minutes and then the rest. When it logs an error, the old one comes back by itself.
- A small function, the canary, uses staging and production like a visitor every 15 minutes, and all the time while a new release gets its traffic.
- GitHub Actions logs in to AWS with OIDC, so no AWS keys are saved anywhere. Every environment has its own role, which can only manage the resources of that environment.
- IAM Access Analyzer checks every IAM policy before it gets applied.
- Each route has its own rate limit, and the routes in API Gateway come from FastAPI's OpenAPI file.

## What happens when somebody opens the page

```text
Browser
  -> CloudFront        one address for the page and the API
       -> AWS WAF      blocks known attacks and addresses that ask too often
       -> S3           the files of the page, which only CloudFront can read
       -> API Gateway  everything under /v1, checks the token and the rate limit
            -> api     refuses a request that didn't come through CloudFront
```

- The firewall belongs to CloudFront's free plan, and previews don't have one.
- The page keeps the access token in memory, and the refresh token is in a cookie that scripts can't read.
- Its Content Security Policy only allows files and requests from its own address, and no inline scripts or styles.
- The types of the page come from the API's OpenAPI file, and a check fails when the two don't fit.
- Every state of the page is tested for WCAG 2.2 AA with axe, on a computer's and a phone's screen and with the engines of Chrome, Safari and Firefox.

## What happens to a webhook

```text
Stripe sandbox
  -> API Gateway       50 requests per second, more get a 429
  -> webhook           checks the signature on the raw body, a wrong one gets a 400
       -> DynamoDB     stores the event once and counts repeats
       -> SQS FIFO     one event at a time for each customer
            -> tries a failed event again after 10 seconds, then less and less often
            -> keeps trying for 8 hours while Stripe or AWS is down or slow
            -> dead-letter queue after 5 other errors -> alert
  -> processor         asks Stripe for the latest subscription and works out the access
       -> DynamoDB     saves the subscription, access, timeline and a message together
  -> publisher         gets the message from the table's stream
       -> EventBridge  passes it on to the four functions below
       -> dead-letter queue after an hour of failed tries -> alert
  -> notifier          writes the emails about payments, trials and endings
  -> watcher           starts the workflow of a late payment and ends its waits
  -> collector         pays a late invoice as soon as there is a new card
  -> refunder          sends the money of an approved refund back
       -> one queue for whatever these four can't handle -> alert
```

The webhook function answers 200 after the event is stored and queued, and 500 when one of the two fails, so Stripe sends it again. Only sandbox events are accepted.

The processor doesn't trust what is inside an event, only what Stripe says at that moment. An event counts as done in the same transaction that saves its result, and a version number refuses older results, so repeats and a wrong order don't change anything.

Every log line names the event, the customer and the trace, so [one search](docs/alerts.md) shows everything that happened to a webhook in all functions.

Every night, one more function compares each account with Stripe. It corrects what is different and sends an alert.

## What Evergreen promises

| Promise | Goal |
| --- | --- |
| Valid webhooks get a 200 | 99.9% |
| Events change the access of their customer within 60 seconds | 99.5% |
| Access checks answer in less than 200 milliseconds | 99% |

- CloudWatch counts them in the logs of staging and production.
- An alert goes off when errors use up what 30 days allow too fast.
- [A page](https://d2icg8a9q5w7h4.cloudfront.net/operator/health) shows how well they were kept in the last 30 days, which alarms are on and what the nightly comparison found. A function saves these numbers every 15 minutes.
- A dashboard for each environment shows them next to the queues, the functions, the alarms and the money that the assistant has used.
- Every alert email links to [what to do about it](docs/alerts.md).

## What happens when a payment fails

```text
day 0    first email     everything still works, with a banner
day 3    reminder
day 7    last email      the account can only read

The workflow stops early when the payment succeeds or the subscription ends.
```

Every unpaid invoice has its own workflow in Step Functions. The days are the customer's own, so in the demo they go by when the test clock moves. Every email is written once, also when a message arrives twice or a function crashes halfway.

## What happens to a question

```text
"Why was I charged twice?"
  -> api               saves the question and sets the money for the answer aside,
                       $0.20 a day for everybody together
       -> SQS FIFO     a queue of its own, so a slow answer never holds back the billing
  -> assistant         Bedrock looks for a prompt attack in the question
       -> Bedrock      gpt-oss-120b gets the question and the facts of this one account
       -> Python       compares every amount, date and invoice number with the facts
            -> one more try when something is wrong
            -> "ask a person" when it's still wrong, or when Bedrock is down

"Please give me my last payment back."
  -> assistant         asks for the refund, if the invoice and the amount fit the rules
  -> a person          approves or rejects it on the operator page, next to the same facts
  -> refunder          the only function with a key that can give money back
```

- The assistant has two tools, and neither has a field for a customer. The customer ID comes from the login token, so a question can't open another account.
- Everything that the assistant can do goes through rules in Python. It can only show the price of another plan and ask for a refund.
- Test questions and attacks check the real model on every pull request that can change an answer.

## Who gets access

| Subscription | Access |
| --- | --- |
| In a trial, or paid | Everything in the plan |
| Set to cancel | Everything until the period ends |
| Late with a payment, for the first 7 days | Everything, with a banner |
| Late with a payment, after that | Read only |
| Canceled, unpaid, paused or never started | The free plan |

A customer who moves to a smaller plan keeps every project, and the ones above the limit become read only. These rules are in `backend/src/evergreen/domain`, which knows nothing about AWS or Stripe's API.

## What the API does

<details>
<summary>The routes for customers</summary>

```text
POST /v1/demo/session                      starts a demo account that lasts 24 hours and logs in
POST /v1/session/refresh                   a new access token for the same session
GET  /v1/me                                the plan, what is in it and what happens next
GET  /v1/access/{feature}                  whether the customer can use a feature right now
POST /v1/checkout                          a page at Stripe to subscribe on
POST /v1/subscription/preview              what a plan change costs today
POST /v1/subscription/change               changes the plan for exactly that price
POST /v1/subscription/cancel               cancels at the end of the period
POST /v1/subscription/resume               undoes the cancellation
POST /v1/portal                            a page at Stripe to change the card on
GET  /v1/invoices                          the invoices, newest first
GET  /v1/timeline                          what each event changed, newest first
GET  /v1/inbox                             the emails, newest first
GET  /v1/assistant/questions               the questions to the assistant with their answers, newest first
POST /v1/assistant/questions               asks the assistant something
POST /v1/assistant/questions/{id}/person   sends a question to a person
POST /v1/demo/refunds/{invoice}/decision   approves the refund of the own demo account
POST /v1/demo/time                         skips a day, a week or the time until the next payment
POST /v1/demo/fail-payment                 makes the next payment fail
POST /v1/demo/resend                       sends the last event 10 more times
POST /v1/demo/shuffle                      sends the events of the last month again in a random order
POST /v1/demo/crash                        stops the processor in the middle of the next event
```

</details>

<details>
<summary>The routes for the operator page. A visitor can use the first six, but only sees their own demo account there</summary>

```text
GET    /v1/admin/customers                                    the customers, newest first, or the one with an ID
GET    /v1/admin/customers/{id}                               what a customer has, and which workflows run for them
GET    /v1/admin/customers/{id}/timeline                      what each event of a customer changed, newest first
GET    /v1/admin/dead-letters                                 the events that failed for good, and why
GET    /v1/admin/requests                                     the refunds and questions that wait for a person
GET    /v1/admin/health                                       how well the promises are kept, and which alarms are on
POST   /v1/admin/customers/{id}/refunds/{invoice}/decision    approves or rejects a refund
POST   /v1/admin/customers/{id}/questions/{question}/answer   answers a question as a person
POST   /v1/admin/dead-letters/redrive                         sends them back to the queue
POST   /v1/session/operator/start                             the address of the login page for operators
POST   /v1/session/operator                                   an access token for the code from that page
POST   /v1/session/operator/refresh                           a new access token for the same login
DELETE /v1/session/operator                                   logs the operator out
```

</details>

- API Gateway checks the token from Cognito on every route that the OpenAPI file doesn't open. The customer ID only comes from that token, and one test asks for another customer's data on every route.
- Every POST that must not happen twice accepts an `Idempotency-Key`, so a request that is sent again only counts once.
- Only one plan change of a customer runs at a time, and the invoice always has the price from the preview.
- [Errors](docs/errors.md) have the format of RFC 9457 and an ID to search for in the logs.

## Run it locally

Docker is the only thing to install.

| Command | What it does |
| --- | --- |
| `docker compose up api` | Shows the API's docs on http://127.0.0.1:8000/docs. Without AWS only `/v1/hello` works |
| `docker compose up page` | Shows the page on http://localhost:5173. `API_URL=https://abc123.cloudfront.net` in front of it connects the page to a deployed environment |
| `docker compose run --rm checks` | Runs the linter, the type checker and the tests |
| `docker compose run --rm page-checks` | Does the same for the page, and builds it |
| `docker compose run --rm page-browser` | Clicks through the page with the engines of Chrome, Safari and Firefox, on a computer's and a phone's screen |
| `docker compose run --rm api-types` | Updates the page's types after a change in the API |
| `docker compose run --rm evals` | Asks the assistant all test questions with the real model at Bedrock, which costs about 5 cents, and shows what it got wrong |
| `docker compose run --rm histories` | Sends the events of 10,000 random subscriptions in a random order with repeats and compares the access, and does the same with 10,000 late payments and their emails |
| `docker compose run --rm build` | Builds the Lambda packages and the page into `dist/` |
| `docker compose run --rm script create_catalog` | Creates the plans and the customer portal in a Stripe sandbox |
| `docker compose run --rm script save_stripe_key` | Saves a Stripe key for the processor, the API or the refunder of an environment |
| `docker compose run --rm script connect_stripe` | Connects a Stripe sandbox to an environment, and disconnects it with `--remove` |
| `docker compose run --rm script create_operator` | Makes a login for the operator page of an environment |
| `docker compose run --rm script republish_messages` | Sends messages again that couldn't be published |
| `docker compose run --rm script retry_failures` | Tries emails, refunds and steps of late payments again that failed |
| `docker compose run --rm script restore_rows` | Copies rows back that an environment has lost, from a restored table |

[Setup](docs/setup.md) explains the commands for Stripe, for operators and for the test questions, and [the page about alerts](docs/alerts.md) explains the last three.

## Folders

| Folder | What is in it |
| --- | --- |
| `backend` | The billing rules, the functions, their tests, the scripts and the test questions for the assistant |
| `frontend` | The page, its tests, its types from the API and the functions that run in CloudFront |
| `infrastructure/bootstrap` | What the pipeline can't create itself: the state bucket, the roles, the keys, the secrets, the alerts and the budget |
| `infrastructure/modules` | The Terraform modules that every environment shares |
| `infrastructure/environments` | Preview, staging and production |
| `tests/smoke` | Tests that run against a deployed environment |
| `tests/load` | The load test, which the workflow `Drill` runs against a copy of staging |
| `docs/errors.md` | What each error of the API means |
| `docs/evals.md` | How good the answers of the assistant are, and which ones were wrong |
| `docs/alerts.md` | What to do about each alert, and when Stripe is down, a secret has leaked or rows are missing |
| `docs/incidents` | What went wrong, why, and what changed after it |

[Setup](docs/setup.md) explains how to run it on another GitHub repository and AWS account.
