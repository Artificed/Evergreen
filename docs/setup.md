# Setup

These steps are done once. After that, every change goes through the pipeline.

## 1. AWS

The pipeline can't create the things it needs to log in, so `infrastructure/bootstrap` is applied by hand. It creates the state bucket, one deploy role for each environment, the read-only drift role, the encryption keys, a place for each secret, the alerts and a budget. Each key costs $1 a month, and there is one for production and one for everything else.

Copy `infrastructure/bootstrap/example.tfvars` to `account.tfvars` in the same folder and fill in the real values. Git ignores that copy.

- `github_repository` has both names with their IDs. `gh api repos/OWNER/REPOSITORY/actions/oidc/customization/sub` shows it in `sub_claim_prefix`, after `repo:`.
- An account can only have one GitHub OIDC provider. Add `create_github_provider = false` if it already has one.
- `alert_email` gets an email when an alarm goes off on staging or production. AWS sends that address a confirmation email for each of the two alert topics first, and the alerts only arrive after the link in it has been clicked. Nobody gets alerts when it's left out.
- Production has [its own AWS account](adr/0054-production-has-its-own-aws-account.md), so these steps are done in both accounts and each one gets its own `environments`.

An account that [AWS Organizations creates](https://docs.aws.amazon.com/organizations/latest/userguide/orgs_manage_accounts_create.html) has a role for the admins of the first one. This profile in `~/.aws/config` uses it:

```ini
[profile evergreen-production]
role_arn = arn:aws:iam::ACCOUNT_ID:role/OrganizationAccountAccessRole
source_profile = default
region = us-east-1
```

Every command in this guide that logs in to AWS uses the account of `AWS_PROFILE`. For anything about production, open a new terminal and run `export AWS_PROFILE=evergreen-production` first, because a terminal that has already logged in to the other account stays in it.

Log in to AWS in the terminal, then open a shell that has the right version of every tool:

```sh
eval "$(aws configure export-credentials --format env)"
docker compose run --rm tools
```

The state bucket doesn't exist before the first run, so the state starts in a local file and then moves into the bucket.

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

For a later change, run `terraform init -reconfigure -backend-config="bucket=$bucket"` and then the same `plan`, check and `apply`. The pipeline can't change this folder, so a pull request that needs a new permission only gets its preview after that.

After a key has been created, wait five minutes before the next deployment. AWS needs that long to accept its alias in permissions.

A new account can only run 10 functions at the same time. Evergreen works with that, but some requests fail when many visitors come at once. This asks AWS for 1,000, which can take a few hours:

```sh
aws service-quotas request-service-quota-increase --region us-east-1 --service-code lambda --quota-code L-B99A9384 --desired-value 1000
```

The assistant asks a model at [Amazon Bedrock](https://docs.aws.amazon.com/bedrock/latest/userguide/model-access.html), and an account can use this one without signing up for anything. This asks it all test questions, which costs about 5 cents:

```sh
eval "$(aws configure export-credentials --format env)"
docker compose run --rm evals
```

## 2. GitHub

**Environments**, in Settings > Environments:

| Environment | Branches that can use it | Approval |
| --- | --- | --- |
| `preview` | All | None |
| `staging` | `main` | None |
| `production` | `main` | Required, and administrators can't skip it |

Add `main` as a branch rule. A tag rule with the same name doesn't let the branch deploy.

**Secrets**, in Settings > Secrets and variables > Actions:

| Secret | Value |
| --- | --- |
| `NONPRODUCTION_ACCOUNT_ID` | The AWS account with the previews and staging |
| `PRODUCTION_ACCOUNT_ID` | The AWS account with production |
| `INFRACOST_CLI_AUTHENTICATION_TOKEN` | A CLI v2 token from the Infracost dashboard, under Organization settings > CLI tokens, for the cost comment on pull requests |

**A ruleset for `main`**, in Settings > Rulesets > New ruleset > Import a ruleset, with [`ruleset.json`](ruleset.json). It only allows changes through a pull request that has passed every check, and it blocks force pushes. The check `evals` also counts as passed when a pull request can't change the assistant's answers and skips it.

**Updates**: install the Renovate app on the repository. It reads `renovate.json` and waits until a release is 7 days old.

**The nightly check**: GitHub turns it off after [60 days without activity](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows) in the repository. The button that turns it on again is in Actions > Nightly.

## 3. Stripe

All environments [share one Stripe sandbox](adr/0055-every-environment-shares-one-stripe-sandbox.md), because an environment skips the events of customers that it doesn't know. Without a sandbox nobody can start a demo account, and a deployment fails in its last step, because [the canary](adr/0065-a-canary-visits-like-a-customer.md) needs one.

Create the sandbox in the Stripe Dashboard and open its [retry settings](https://dashboard.stripe.com/revenue_recovery/retries). When all retries for a payment fail, the subscription should be canceled.

Each script below asks for a key of that sandbox without showing it, and refuses anything that isn't a sandbox key. A key with only the right permissions comes from **Create secret key** on the API keys page, and then **Assign permissions to your key**:

| Script | Permissions of the key |
| --- | --- |
| `create-catalog` | Write for Products, Prices, Customer Portal, Payment Method Configurations and the features of Entitlements (`product_write`, `plan_write`, `customer_portal_write`, `payment_method_configurations_write`, `feature_write`) |
| `save-stripe-key` for the processor | Read for Subscriptions, Entitlements, Invoices, Test Clocks, and Charges and Refunds (`subscription_read`, `entitlement_read`, `invoice_read`, `billing_clock_read`, `charge_read`) |
| `save-stripe-key` for the API | Write for Checkout Sessions, Customer Portal, Customers, Invoices, Payment Methods, Subscriptions and Test Clocks, and Read for Prices (`checkout_session_write`, `customer_portal_write`, `customer_write`, `invoice_write`, `payment_method_write`, `subscription_write`, `billing_clock_write`, `plan_read`) |
| `save-stripe-key` for the refunder | Write for Credit Notes (`credit_note_write`) |
| `connect-stripe` | Write for Webhook Endpoints (`webhook_write`) |

Run them in this order. All of them except the first also need AWS. The keys have to be there before the first deployment, and `connect-stripe` comes after it, because it looks for the address of the API. Until then the canary waits for an event that Stripe can't send yet, so the first deployment of staging and production stops in its last step. Run the failed job again after `connect-stripe`.

```sh
docker compose run --rm create-catalog

eval "$(aws configure export-credentials --format env)"
docker compose run --rm save-stripe-key staging processor
docker compose run --rm save-stripe-key staging api
docker compose run --rm save-stripe-key staging refunder
docker compose run --rm connect-stripe staging
```

- `create-catalog` creates the products, prices and features from `backend/src/evergreen/domain/plans.py`, and the settings of the customer portal. It also turns off Link in the sandbox's default settings, because the portal would ask for a phone number otherwise. When it runs again, it only changes what is different.
- `save-stripe-key` tries every permission in the table and says which one is missing, and it doesn't accept a key that can do everything. The processor asks Stripe for the latest subscription with its key, and so does the nightly comparison. Until that is saved, neither of them starts and events end up in the dead-letter queue after 3 tries. The API and the nightly cleanup share the second key. Until that is saved, the routes that need Stripe answer with a 503. The refunder is the only function that can give money back. Until its key is saved, approved refunds end up in the queue for failures. A function that already runs can keep using an older key for up to 5 minutes.
- `connect-stripe` finds the API of the environment in AWS. It creates the webhook endpoint with the events and the API version from the code, saves the signing secret in SSM, and removes the endpoint that the environment had before. Run it again after the events or the API version have changed.

For a preview, use `preview` for its keys, and connect it by its name, like `connect-stripe pr-12`. All previews share their keys and one signing secret, so only the one that was connected last accepts webhooks. After the pull request is closed, `connect-stripe pr-12 --remove` takes the endpoint away again. Otherwise Stripe [waits up to 10 seconds](https://docs.stripe.com/checkout/fulfillment) for it before it sends a customer back from the payment page.

## 4. An operator

An operator needs a name and an authenticator app on their phone. The name isn't an email address, because it's in the logs.

```sh
eval "$(aws configure export-credentials --format env)"
docker compose run --rm create-operator staging ada
```

It asks for a password, which needs 20 characters or more, with small and capital letters, numbers and symbols. Then it shows a QR code for the app, asks for the 6 digits that appear there, and prints the address of the operator page.

After a lost phone or a forgotten password, `--replace` at the end deletes the old login and makes a new one. This deletes a login for good:

```sh
pool=$(aws cognito-idp list-user-pools --max-results 60 --query "UserPools[?Name=='evergreen-staging-users'].Id" --output text)
aws cognito-idp admin-delete-user --user-pool-id "$pool" --username ada
```

Somebody who is logged in at that moment can go on for up to 15 minutes.
