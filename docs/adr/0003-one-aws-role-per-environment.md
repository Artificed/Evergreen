# 3. GitHub logs in to AWS with one role per environment

Accepted on 22 December 2026.

## Problem

The pipeline needs access to AWS, and every branch can run its own code in it. The pipeline also creates IAM roles, so it could create one with more access than it has itself.

## Options

- AWS keys saved in GitHub
- GitHub's OIDC login, with one role for everything
- GitHub's OIDC login, with one role for each environment and a permissions boundary

## Choice

One role for each environment.

- A role only trusts this repository and one GitHub environment. Staging and production also need the `main` branch.
- A role only manages resources with the name of its environment, like `evergreen-pr-*`.
- Every role that the pipeline creates has to carry `evergreen-boundary`, a policy that caps what that role can ever do.
- The nightly drift check has its own role that can only read.

The trust policy checks the repository by its ID, because the name in GitHub's login token changes when a repository gets renamed.

## Downside

Each new AWS service needs new permissions in `infrastructure/bootstrap` first, and that folder is applied by hand. API Gateway gives its APIs random IDs, so those are kept apart by their `Environment` tag instead of their name. An API in the same account without that tag isn't protected.
