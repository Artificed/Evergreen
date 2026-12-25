# Setup

These steps are done once. After that, every change goes through the pipeline, apart from the ones in `infrastructure/bootstrap`.

## 1. AWS

`infrastructure/bootstrap` has what the pipeline can't create itself: the state bucket, its roles, the encryption keys, the secrets, the alerts and a budget. It's applied by hand, once in the account for previews and staging and once in the account for production. Each account gets one encryption key, which costs $1 a month.

Copy `example.tfvars` to `account.tfvars` in that folder and fill it in. Git ignores the copy.

- `environments` lists what lives in the account: `["preview", "staging"]` in the first one and `["production"]` in the second.
- `github_repository` has both names with their IDs. `gh api repos/OWNER/REPOSITORY/actions/oidc/customization/sub` shows them in `sub_claim_prefix`, after `repo:`.
- `create_github_provider = false` is for an account that already has GitHub's OIDC provider.
- `alert_email` gets a confirmation email from AWS for each alert topic, and alerts only arrive after its link has been clicked.

Log in to AWS, then open a shell that has the right version of every tool. `AWS_PROFILE` decides which account all commands here use, so production needs its own terminal:

```sh
eval "$(aws configure export-credentials --format env)"
docker compose run --rm tools
```

The state bucket doesn't exist before the first run, so the state starts in a local file and then moves into the bucket:

```sh
cd infrastructure/bootstrap
printf 'terraform {\n  backend "local" {}\n}\n' > backend_override.tf
terraform init -reconfigure
terraform plan -var-file=account.tfvars -out=change.tfplan
../../tools/check-policies.sh infrastructure/bootstrap
terraform apply change.tfplan

bucket=$(terraform output -raw state_bucket)
rm backend_override.tf
terraform init -migrate-state -backend-config="bucket=$bucket"
rm terraform.tfstate*
```

A later change needs `terraform init -reconfigure -backend-config="bucket=$bucket"` and then the same plan, check and apply. It has to be applied before the pull request that uses it gets its preview.

After the first run, wait five minutes before the first deployment. AWS needs that long to accept the alias of a new key in permissions.

A new AWS account can only run 10 functions at the same time. This asks for 1,000, which can take a few hours:

```sh
aws service-quotas request-service-quota-increase --region us-east-1 --service-code lambda --quota-code L-B99A9384 --desired-value 1000
```

The assistant's model on Amazon Bedrock works without signing up for it. `docker compose run --rm evals` asks it all test questions, which costs about 5 cents.

## 2. GitHub

**Environments**, in Settings > Environments:

| Environment | Branches that can use it | Approval |
| --- | --- | --- |
| `preview` | All | None |
| `staging` | `main` | None |
| `production` | `main` | Required, and administrators can't skip it |

Add `main` as a branch rule. A tag rule with the same name doesn't let the branch deploy.

**Secrets**, in Settings > Secrets and variables > Actions: `NONPRODUCTION_ACCOUNT_ID` and `PRODUCTION_ACCOUNT_ID` are the IDs of the two AWS accounts.

**A ruleset for `main`**, in Settings > Rulesets > New ruleset > Import a ruleset, with [`ruleset.json`](../.github/ruleset.json). It only allows pull requests that have passed every check, and no force pushes.

**Renovate**: install the app on the repository, and it reads `renovate.json`.

GitHub turns the workflows **Nightly** and **CodeQL** off after 60 days without activity in the repository. Their pages under Actions have a button that turns them on again.

## 3. Stripe

All environments share one Stripe sandbox. Create it in the Stripe Dashboard, and in its [retry settings](https://dashboard.stripe.com/revenue_recovery/retries) choose that a subscription gets cancelled when all retries for a payment fail.

Each script below asks for a restricted key of that sandbox, made on the API keys page with **Create secret key** and **Assign permissions to your key**:

| Script | Write | Read |
| --- | --- | --- |
| `create_catalog` | Products, Prices, Customer Portal, Payment Method Configurations, Entitlements features | |
| `save_stripe_key` for the processor | | Subscriptions, Entitlements, Invoices, Test Clocks, Charges and Refunds |
| `save_stripe_key` for the API | Checkout Sessions, Customer Portal, Customers, Invoices, Payment Methods, Subscriptions, Test Clocks | Prices |
| `save_stripe_key` for the refunder | Credit Notes | |
| `connect_stripe` | Webhook Endpoints | |

The first four commands come before the first deployment, and the last one after it, because it needs the address of the API:

```sh
docker compose run --rm script create_catalog

eval "$(aws configure export-credentials --format env)"
docker compose run --rm script save_stripe_key staging processor
docker compose run --rm script save_stripe_key staging api
docker compose run --rm script save_stripe_key staging refunder

docker compose run --rm script connect_stripe staging
```

`preview` needs the three keys too. `production` needs the keys and `connect_stripe`, in the terminal of its own account.

**Actions > Release > Run workflow** on `main` starts the first deployment. In staging and in production it fails at **Shift the traffic to this release**, because Stripe isn't connected yet. Re-run the failed jobs after `connect_stripe`.

- `create_catalog` creates the plans from `backend/src/evergreen/domain/plans.py` and the settings of the customer portal. It can run again after a change.
- `save_stripe_key` refuses a key that misses a permission from the table or has full access. Functions that already run can keep using an older key for up to 5 minutes.
- `connect_stripe` creates the webhook endpoint and saves its signing secret. Run it again after the list of events or the API version has changed.

The tests use a fake Stripe. A few of them, stories of plan changes and refunds, can also run with the sandbox and have to come to the same amounts there. They need the secret key of the sandbox, and they're worth a run after the API version has changed:

```sh
read -rs STRIPE_SANDBOX_KEY && export STRIPE_SANDBOX_KEY
docker compose run --rm -e STRIPE_SANDBOX_KEY checks pytest tests/api/test_billing_stories.py
```

A preview uses the keys that were saved for `preview` and gets connected by its name, like `connect_stripe pr-12`. All previews share one signing secret, so only the one that was connected last accepts webhooks. After the pull request is closed, `connect_stripe pr-12 --remove` deletes the endpoint.

## 4. An operator

```sh
eval "$(aws configure export-credentials --format env)"
docker compose run --rm script create_operator staging ada
```

It asks for a password with 20 characters or more, shows a QR code for an authenticator app, and prints the address of the operator page. The name ends up in the logs, so it isn't an email address.

After a lost phone or a forgotten password, `--replace` at the end makes a new login. This deletes one:

```sh
pool=$(aws cognito-idp list-user-pools --max-results 60 --query "UserPools[?Name=='evergreen-staging-users'].Id" --output text)
aws cognito-idp admin-delete-user --user-pool-id "$pool" --username ada
```

Somebody who is logged in at that moment can go on for up to 15 minutes.
