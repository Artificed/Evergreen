# 6. The drift check rebuilds the deployed commit

Accepted on 22 December 2026.

## Problem

`terraform plan` compares AWS with the code. Production can run an older commit than `main` while a release waits for approval, so a plan from `main` would report changes that nobody made by hand.

## Options

- A plan with the code on `main`
- `terraform plan -refresh-only`, which compares AWS with the last state instead of the code
- A plan with the code and the build of the deployed commit

## Choice

The state of each environment holds the commit that is deployed. Every night the pipeline builds that commit again and runs `terraform plan` with a role that can only read. Any difference fails the run.

## Downside

It costs an extra build every night, and it only works while building a commit twice gives identical files.
