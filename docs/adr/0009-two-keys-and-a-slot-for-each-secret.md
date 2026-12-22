# 9. Two encryption keys, and secrets that Terraform never saves

Accepted on 22 December 2026.

## Problem

The table, the queues, the alerts, Stripe's signing secret and the processor's Stripe key have to be encrypted with a key of our own. Every KMS key costs $1 a month, and a secret that goes through Terraform normally ends up in its state file.

## Options

For the keys:

- One key for the whole account
- One key for every environment, with a new one for each preview
- One key for production, and one that staging and the previews share

For the secrets:

- AWS Secrets Manager
- SSM Parameter Store, filled in by hand
- SSM Parameter Store, where Terraform makes an empty slot and a script fills it

## Choice

Production has its own key, and staging and the previews share the other one. `infrastructure/bootstrap` creates both, and the pipeline can't create any. A function can only use the key through DynamoDB, SQS and SSM, and only for the table, queue and secret of its own environment.

Every environment gets one SSM parameter for the signing secret and one for the processor's Stripe key. Terraform fills the first with a random value that it doesn't save anywhere, using a write-only argument, and `backend/scripts/connect_stripe.py` replaces it with the real one. An environment that isn't connected to Stripe yet refuses every webhook with a 400. The second starts with a text that isn't a key, so the processor doesn't start until `backend/scripts/save_stripe_key.py` has saved a real one. The pipeline has no permission to read any of these secrets.

## Downside

All previews share one signing secret, so only one of them can be connected to Stripe at a time. Changing one of these parameters in Terraform also gives it its first value back, and its script has to run again after that.

AWS charges another $1 a month for each of a key's first two rotations, which happen once a year. Both keys together start at $2 a month and end at $6.
