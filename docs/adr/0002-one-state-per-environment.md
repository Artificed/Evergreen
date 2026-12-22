# 2. Every environment has its own Terraform state

Accepted on 22 December 2026.

## Problem

Previews get created and removed all the time, often several at once, and a mistake in one of them must never reach staging or production.

## Options

- One state for everything
- One folder, with a Terraform workspace for each environment
- One folder and one state file for each environment

## Choice

One thin folder for each environment that sets a few values and calls the shared `evergreen` module. The state files are in one versioned S3 bucket per AWS account, like `preview/pr-12/terraform.tfstate`, and S3 also holds the lock. Each deploy role can only open the state of its own environment.

## Downside

The three folders look almost the same. The bucket and the deploy roles also have to exist before the pipeline can run, so `infrastructure/bootstrap` is applied by hand.
