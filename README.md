# Evergreen

The billing side of a small SaaS app, built with Python on AWS Lambda and Stripe. Stripe takes the payments, and Evergreen makes sure that each customer has the right access, even when webhooks arrive twice, arrive in the wrong order, or fail halfway.

It's being built in phases. The first one is the foundation: the pipeline, the environments and a `hello` route.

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

## Run it locally

Docker is the only thing to install.

| Command | What it does |
| --- | --- |
| `docker compose up api` | Starts the API on http://127.0.0.1:8000/v1/hello, with its docs on `/docs` |
| `docker compose run --rm checks` | Runs the linter, the type checker and the tests |
| `docker compose run --rm build` | Builds the Lambda packages into `dist/` |

## Folders

| Folder | What is in it |
| --- | --- |
| `backend` | The API, its tests and the build script |
| `infrastructure/bootstrap` | What the pipeline needs before it can run: the state bucket, the roles and the budget |
| `infrastructure/modules` | The Terraform modules that every environment shares |
| `infrastructure/environments` | Preview, staging and production |
| `tests/smoke` | Tests that run against a deployed environment |
| `docs/adr` | The design decisions, with their downsides |

[Setup](docs/setup.md) explains how to run it on another GitHub repository and AWS account.

## Numbers

| Number | Result |
| --- | --- |
| Webhook answer time, median and 95th percentile | not measured yet |
| Time from a Stripe event to the changed access | not measured yet |
| Access check time, 95th percentile | not measured yet |
| Load test, events per second and errors | not measured yet |
| 100 duplicate webhooks | not measured yet |
| Random orders tested by the property test, and how many failed | not measured yet |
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
