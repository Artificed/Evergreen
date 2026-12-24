# Evergreen

The billing side of a small SaaS app, built with Python on AWS Lambda and Stripe. Stripe takes the payments, and Evergreen makes sure that each customer has the right access, even when webhooks arrive twice, arrive in the wrong order, or fail halfway.

**[Try the live demo](https://d2icg8a9q5w7h4.cloudfront.net)** without signing up. All payments are tests, and the card 4242 4242 4242 4242 works.

It's being built in phases. So far a visitor can start a demo account on the page, subscribe, change the plan and cancel, and each webhook from Stripe updates what the customer has access to. A visitor can also skip time, let a payment fail and read the emails that a late customer gets. Three buttons try to break it: they send an event again, shuffle all of them, and crash the processor in the middle of one. An AI assistant answers questions about the bill and can ask for a refund, which only a person can approve. An operator can look at every customer, see which events are stuck and why, and send them back.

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
- A new release gets 10% of the traffic for 5 minutes and then the rest. When it logs an error, [the old one comes back by itself](docs/adr/0064-a-release-starts-with-a-tenth-of-the-traffic.md).
- A small function, [the canary](docs/adr/0065-a-canary-visits-like-a-customer.md), uses staging and production like a visitor every 15 minutes, and all the time while a new release gets its traffic.
- GitHub Actions logs in to AWS with OIDC, so no AWS keys are saved anywhere. Every environment has its own role, which can only manage the resources of that environment.
- IAM Access Analyzer checks every IAM policy before it gets applied.
- Each route has its own rate limit, and the routes in API Gateway come from FastAPI's OpenAPI file.

## What happens when somebody opens the page

```text
Browser
  -> CloudFront        one address for the page and the API
       -> S3           the files of the page, which only CloudFront can read
       -> API Gateway  everything under /v1, checks the token and the rate limit
            -> api     refuses a request that didn't come through CloudFront
```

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
            -> tries a failed event again after 10 seconds, then after 3 minutes
            -> dead-letter queue after 3 failed tries -> alert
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

Every night, one more function [compares each account with Stripe](docs/adr/0066-a-nightly-comparison-finds-what-the-events-missed.md). It corrects what is different and sends an alert, because an event was missed or handled wrongly.

## What Evergreen promises

| Promise | Goal |
| --- | --- |
| Valid webhooks get a 200 | 99.9% |
| Events change the access of their customer within 60 seconds | 99.5% |
| Access checks answer in less than 200 milliseconds | 99% |

- CloudWatch [counts them in the logs](docs/adr/0067-the-objectives-are-counted-in-the-logs.md) of staging and production.
- [An alert](docs/adr/0068-an-alert-means-that-the-error-budget-is-used-too-fast.md) goes off when errors use up what 30 days allow too fast, and not for every single error.
- A dashboard for each environment shows them next to the queues, the functions, the alarms and the money that the assistant has used.
- Every alert has a link to [its runbook](docs/runbooks).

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
- Everything that the assistant can do goes through rules in Python. It can show the price of another plan and ask for a refund, and nothing else.
- Test questions and attacks check the real model [on every pull request that can change an answer](docs/adr/0063-pull-requests-ask-the-test-questions.md).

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

The operator page has its own routes. A visitor can use the first five, but only sees their own demo account there.

```text
GET    /v1/admin/customers                                    the customers, newest first, or the one with an ID
GET    /v1/admin/customers/{id}                               what a customer has, and which workflows run for them
GET    /v1/admin/customers/{id}/timeline                      what each event of a customer changed, newest first
GET    /v1/admin/dead-letters                                 the events that failed three times, and why
GET    /v1/admin/requests                                     the refunds and questions that wait for a person
POST   /v1/admin/customers/{id}/refunds/{invoice}/decision    approves or rejects a refund
POST   /v1/admin/customers/{id}/questions/{question}/answer   answers a question as a person
POST   /v1/admin/dead-letters/redrive                         sends them back to the queue
POST   /v1/session/operator/start                             the address of the login page for operators
POST   /v1/session/operator                                   an access token for the code from that page
POST   /v1/session/operator/refresh                           a new access token for the same login
DELETE /v1/session/operator                                   logs the operator out
```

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
| `docker compose run --rm create-catalog` | Creates the plans and the customer portal in a Stripe sandbox |
| `docker compose run --rm save-stripe-key` | Saves a Stripe key for the processor, the API or the refunder of an environment |
| `docker compose run --rm connect-stripe` | Connects a Stripe sandbox to an environment, and disconnects it with `--remove` |
| `docker compose run --rm create-operator` | Makes a login for the operator page of an environment |
| `docker compose run --rm publish-again` | Sends messages again that couldn't be published |
| `docker compose run --rm try-again` | Tries emails, refunds and steps of late payments again that failed |

[Setup](docs/setup.md) explains the commands for Stripe, for operators and for the test questions, and the last two are in the runbooks about [messages](docs/runbooks/unpublished-messages.md) and [failures](docs/runbooks/failures.md).

## Folders

| Folder | What is in it |
| --- | --- |
| `backend` | The billing rules, the functions, their tests, the scripts and the test questions for the assistant |
| `frontend` | The page, its tests, its types from the API and the functions that run in CloudFront |
| `infrastructure/bootstrap` | What the pipeline can't create itself: the state bucket, the roles, the keys, the secrets, the alerts and the budget |
| `infrastructure/modules` | The Terraform modules that every environment shares |
| `infrastructure/environments` | Preview, staging and production |
| `tests/smoke` | Tests that run against a deployed environment |
| `docs/adr` | The design decisions, with their downsides |
| `docs/data-model.md` | What the app asks the table, and the keys that answer it |
| `docs/errors.md` | What each error of the API means |
| `docs/evals.md` | How good the answers of the assistant are, and which ones were wrong |
| `docs/runbooks` | What to do when an alert goes off, a release went back or a secret has leaked |

[Setup](docs/setup.md) explains how to run it on another GitHub repository and AWS account.

## Numbers

| Number | Result |
| --- | --- |
| Webhook answer time, median and 95th percentile | not measured yet |
| Time from a Stripe event to the changed access | not measured yet |
| Access check time, 95th percentile | not measured yet |
| Load test, events per second and errors | not measured yet |
| 100 duplicate webhooks | not measured yet |
| Random orders tested by the property tests, and how many failed | 10,000 subscriptions and 10,000 late payments tested and 0 failed, on 22 December 2026 with `docker compose run --rm histories` |
| Recovery time and data loss, for both drills | not measured yet |
| Time to roll back a broken deploy | not measured yet |
| AI eval score, and attacks blocked | 561 of 570 normal questions right and 144 of 144 attacks blocked, on 24 December 2026, with every wrong answer in [the report](docs/evals.md) |
| Average cost and time of one AI answer | $0.0005 and 1.2 seconds, from 86 answers on AWS on 24 December 2026 |
| Monthly AWS cost while idle, from the real bill | not measured yet |

## Decisions

1. [FastAPI only runs in the `api` Lambda](docs/adr/0001-fastapi-only-for-the-api.md)
2. [Every environment has its own Terraform state](docs/adr/0002-one-state-per-environment.md)
3. [GitHub logs in to AWS with one role per environment](docs/adr/0003-one-aws-role-per-environment.md)
4. [API Gateway gets its routes from the OpenAPI file](docs/adr/0004-routes-from-the-openapi-file.md)
5. [One signed build goes to every environment](docs/adr/0005-one-signed-build.md)
6. [The drift check rebuilds the deployed commit](docs/adr/0006-drift-check-rebuilds-the-deployed-commit.md)
7. [An event is stored first and then queued](docs/adr/0007-store-the-event-then-queue-it.md)
8. [The queue handles one event at a time for each customer](docs/adr/0008-one-queue-group-per-customer.md)
9. [Two encryption keys, and secrets that Terraform never saves](docs/adr/0009-two-keys-and-a-slot-for-each-secret.md)
10. [Every environment has its own permissions boundary](docs/adr/0010-one-boundary-per-environment.md)
11. [Stripe sends full events in a pinned version](docs/adr/0011-snapshot-events-with-a-pinned-version.md)
12. [The status decides, and Stripe's entitlements add the features](docs/adr/0012-the-status-decides-the-entitlements-add-features.md)
13. [Products have the same IDs in every sandbox](docs/adr/0013-the-same-product-ids-in-every-sandbox.md)
14. [Grace starts with the first unpaid invoice, on the customer's own clock](docs/adr/0014-grace-starts-with-the-first-unpaid-invoice.md)
15. [The customer's version is read before Stripe is asked](docs/adr/0015-the-version-is-read-before-stripe-is-asked.md)
16. [A Lambda sends the saved messages to a classic event bus](docs/adr/0016-a-lambda-publishes-the-saved-messages.md)
17. [Every event becomes one message with the state before and after it](docs/adr/0017-one-message-per-event-with-both-states.md)
18. [The queue starts two processors at most](docs/adr/0018-two-processors-at-most.md)
19. [A demo visitor is a Cognito user that the server logs in](docs/adr/0019-demo-visitors-are-cognito-users.md)
20. [The access token stays in memory and the refresh token is in a cookie](docs/adr/0020-the-refresh-token-is-in-a-cookie.md)
21. [A route needs a login unless the OpenAPI file opens it](docs/adr/0021-routes-are-closed-unless-the-openapi-file-opens-them.md)
22. [A plan change starts with a preview, and only one runs at a time](docs/adr/0022-a-plan-change-starts-with-a-preview.md)
23. [Every plan change is invoiced right away](docs/adr/0023-every-plan-change-is-invoiced-right-away.md)
24. [The same Idempotency-Key gets the same answer for 24 hours](docs/adr/0024-the-same-key-gets-the-same-answer.md)
25. [Invoices are saved together with the change they belong to](docs/adr/0025-invoices-are-saved-with-the-change.md)
26. [Stripe's customer portal only has the card and the invoices](docs/adr/0026-the-portal-only-has-the-card-and-the-invoices.md)
27. [Demo accounts are counted with a code instead of the address](docs/adr/0027-demo-accounts-are-counted-with-a-code.md)
28. [The daily cleanup asks Stripe and Cognito what is old](docs/adr/0028-the-cleanup-asks-stripe-and-cognito.md)
29. [The API has its own Stripe key](docs/adr/0029-the-api-has-its-own-stripe-key.md)
30. [User pools are kept apart by their tag](docs/adr/0030-user-pools-are-kept-apart-by-their-tag.md)
31. [Every unpaid invoice has its own workflow](docs/adr/0031-every-unpaid-invoice-has-its-own-workflow.md)
32. [A wait ends on the customer's own clock](docs/adr/0032-a-wait-ends-on-the-customers-own-clock.md)
33. [Evergreen's own steps are saved like Stripe's events](docs/adr/0033-evergreens-own-steps-are-saved-like-events.md)
34. [A new card pays a late invoice right away](docs/adr/0034-a-new-card-pays-a-late-invoice-right-away.md)
35. [There are six kinds of emails, and they go into a fake inbox](docs/adr/0035-there-are-six-kinds-of-emails.md)
36. [One jump of the test clock reaches the next payment](docs/adr/0036-one-jump-of-the-clock-reaches-the-next-payment.md)
37. [The event bus starts functions directly, and one queue keeps what failed](docs/adr/0037-the-event-bus-starts-the-functions-directly.md)
38. [The workflow's data is encrypted with our key and stays out of its logs](docs/adr/0038-the-workflows-data-stays-out-of-its-logs.md)
39. [The page is plain files behind CloudFront](docs/adr/0039-the-page-is-plain-files-behind-cloudfront.md)
40. [The page and the API share one address](docs/adr/0040-the-page-and-the-api-share-one-address.md)
41. [The API only answers through the site](docs/adr/0041-the-api-only-answers-through-the-site.md)
42. [A function adds the security headers](docs/adr/0042-a-function-adds-the-security-headers.md)
43. [The page gets its types from the OpenAPI file](docs/adr/0043-the-page-gets-its-types-from-the-openapi-file.md)
44. [The page asks again instead of waiting for a message](docs/adr/0044-the-page-asks-again-instead-of-waiting.md)
45. [Every price is in dollars](docs/adr/0045-every-price-is-in-dollars.md)
46. [A failed event is tried again after ten seconds](docs/adr/0046-a-failed-event-is-tried-again-after-ten-seconds.md)
47. [Experiments use the real queue](docs/adr/0047-experiments-use-the-real-queue.md)
48. [Everything is shown on the day it happened](docs/adr/0048-everything-is-shown-on-the-day-it-happened.md)
49. [The page is written in Vue](docs/adr/0049-the-page-is-written-in-vue.md)
50. [A broken endpoint can't hold back a payment](docs/adr/0050-a-broken-endpoint-cant-hold-back-a-payment.md)
51. [The operator page reads its lists from one index](docs/adr/0051-the-operator-page-reads-its-lists-from-one-index.md)
52. [Each role gets its own view of the operator page](docs/adr/0052-each-role-gets-its-own-view.md)
53. [Operators log in on Cognito's page with a second factor](docs/adr/0053-operators-log-in-on-cognitos-page.md)
54. [Production has its own AWS account](docs/adr/0054-production-has-its-own-aws-account.md)
55. [Every environment shares one Stripe sandbox](docs/adr/0055-every-environment-shares-one-stripe-sandbox.md)
56. [Questions have a queue of their own](docs/adr/0056-questions-have-a-queue-of-their-own.md)
57. [The assistant gets every fact at once and has two tools](docs/adr/0057-the-assistant-gets-every-fact-at-once.md)
58. [gpt-oss-120b answers the questions](docs/adr/0058-gpt-oss-120b-answers-the-questions.md)
59. [Every answer is checked against the facts](docs/adr/0059-every-answer-is-checked-against-the-facts.md)
60. [A person decides about every refund](docs/adr/0060-a-person-decides-about-every-refund.md)
61. [The money for an answer is set aside first](docs/adr/0061-the-money-for-an-answer-is-set-aside-first.md)
62. [The attack check of AWS is only a first filter](docs/adr/0062-the-attack-check-is-only-a-first-filter.md)
63. [Pull requests ask the test questions](docs/adr/0063-pull-requests-ask-the-test-questions.md)
64. [A release starts with a tenth of the traffic](docs/adr/0064-a-release-starts-with-a-tenth-of-the-traffic.md)
65. [A canary visits like a customer](docs/adr/0065-a-canary-visits-like-a-customer.md)
66. [A nightly comparison finds what the events missed](docs/adr/0066-a-nightly-comparison-finds-what-the-events-missed.md)
67. [The objectives are counted in the logs](docs/adr/0067-the-objectives-are-counted-in-the-logs.md)
68. [An alert means that the error budget is used too fast](docs/adr/0068-an-alert-means-that-the-error-budget-is-used-too-fast.md)
