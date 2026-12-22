# Evergreen

The billing side of a small SaaS app, built with Python on AWS Lambda and Stripe. Stripe takes the payments, and Evergreen makes sure that each customer has the right access, even when webhooks arrive twice, arrive in the wrong order, or fail halfway.

It's being built in phases. So far it receives Stripe's webhooks, works out what each customer has access to, and tells the rest of the app about every change. Logging in and subscribing through the API come next.

## From a change to production

```text
pull request opened    checks -> preview on AWS (pr-12) -> smoke tests
pull request closed    preview removed -> check that nothing is left

merge to main          one signed build -> staging -> smoke tests
                                        -> approval -> production -> smoke tests

every night            staging and production compared with the code
                       forgotten previews removed
```

- GitHub Actions logs in to AWS with OIDC, so no AWS keys are saved anywhere. Every environment has its own role, which can only manage the resources of that environment.
- IAM Access Analyzer checks every IAM policy before it gets applied.
- Each route has its own rate limit, and the routes in API Gateway come from FastAPI's OpenAPI file.

## What happens to a webhook

```text
Stripe sandbox
  -> API Gateway       50 requests per second, more get a 429
  -> webhook           checks the signature on the raw body, a wrong one gets a 400
       -> DynamoDB     stores the event once and counts repeats
       -> SQS FIFO     one event at a time for each customer
            -> dead-letter queue after 3 failed tries -> alert
  -> processor         asks Stripe for the latest subscription and works out the access
       -> DynamoDB     saves the subscription, access, timeline and a message together
  -> publisher         gets the message from the table's stream
       -> EventBridge  passes it on to everything that listens
       -> dead-letter queue after an hour of failed tries -> alert
```

The webhook function answers 200 after the event is stored and queued, and 500 when one of the two fails, so Stripe sends it again. Only sandbox events are accepted.

The processor doesn't trust what is inside an event, only what Stripe says at that moment. An event counts as done in the same transaction that saves its result, and a version number refuses older results, so repeats and a wrong order don't change anything.

## Who gets access

| Subscription | Access |
| --- | --- |
| In a trial, or paid | Everything in the plan |
| Set to cancel | Everything until the period ends |
| Late with a payment, for the first 7 days | Everything, with a banner |
| Late with a payment, after that | Read only |
| Canceled, unpaid, paused or never started | The free plan |

A customer who moves to a smaller plan keeps every project, and the ones above the limit become read only. These rules are in `backend/src/evergreen/domain`, which knows nothing about AWS or Stripe's API.

## Run it locally

Docker is the only thing to install.

| Command | What it does |
| --- | --- |
| `docker compose up api` | Starts the API on http://127.0.0.1:8000/v1/hello, with its docs on `/docs` |
| `docker compose run --rm checks` | Runs the linter, the type checker and the tests |
| `docker compose run --rm histories` | Sends the events of 10,000 random subscriptions in a random order with repeats, and compares the access |
| `docker compose run --rm build` | Builds the Lambda packages into `dist/` |
| `docker compose run --rm create-catalog` | Creates the plans in a Stripe sandbox |
| `docker compose run --rm save-stripe-key` | Saves the processor's Stripe key for an environment |
| `docker compose run --rm connect-stripe` | Connects a Stripe sandbox to an environment |
| `docker compose run --rm publish-again` | Sends messages again that couldn't be published |

[Setup](docs/setup.md#3-stripe) explains the three commands for Stripe, and [a runbook](docs/runbooks/unpublished-messages.md) explains the last one.

## Folders

| Folder | What is in it |
| --- | --- |
| `backend` | The billing rules, the functions, their tests and the scripts |
| `infrastructure/bootstrap` | What the pipeline can't create itself: the state bucket, the roles, the keys, the secrets, the alerts and the budget |
| `infrastructure/modules` | The Terraform modules that every environment shares |
| `infrastructure/environments` | Preview, staging and production |
| `tests/smoke` | Tests that run against a deployed environment |
| `docs/adr` | The design decisions, with their downsides |
| `docs/data-model.md` | What the app asks the table, and the keys that answer it |
| `docs/runbooks` | What to do when an alert goes off |

[Setup](docs/setup.md) explains how to run it on another GitHub repository and AWS account.

## Numbers

| Number | Result |
| --- | --- |
| Webhook answer time, median and 95th percentile | not measured yet |
| Time from a Stripe event to the changed access | not measured yet |
| Access check time, 95th percentile | not measured yet |
| Load test, events per second and errors | not measured yet |
| 100 duplicate webhooks | not measured yet |
| Random orders tested by the property test, and how many failed | 10,000 tested and 0 failed, on 22 December 2026 with `docker compose run --rm histories` |
| Recovery time and data loss, for both drills | not measured yet |
| Time to roll back a broken deploy | not measured yet |
| AI eval score, and attacks blocked | not measured yet |
| Average cost and time of one AI answer | not measured yet |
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
