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
- Every role that the pipeline creates has to carry a permissions boundary, a policy that caps what that role can ever do. Each environment has its own since [decision 10](0010-one-boundary-per-environment.md).
- The nightly drift check has its own role that can only read.

GitHub's login token holds the repository's name and ID, like `owner@123/name@456`, and the trust policy only accepts that exact value. Someone who takes over an old name has a different ID, so they can't log in.

## Downside

Renaming the repository breaks the login until `infrastructure/bootstrap` is applied again. Each new AWS service also needs new permissions there first, and that folder is applied by hand. API Gateway gives its APIs random IDs, so those are kept apart by their `Environment` tag instead of their name. A role can't change an API that carries another environment's tag, and it can't take that tag off either. An API in the same account without that tag isn't protected. The API's stage has no tags, because the permission to create a stage with tags would also let a preview add one to staging's API.
