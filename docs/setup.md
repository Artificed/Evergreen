# Setup

These steps are done once. After that, every change goes through the pipeline.

## 1. AWS

The pipeline can't create the things it needs to log in, so `infrastructure/bootstrap` is applied by hand. It creates the state bucket, one deploy role for each environment, the read-only drift role, the encryption keys, a place for each Stripe secret, the alerts and a budget. Each key costs $1 a month, and there is one for production and one for everything else.

Save the values in `infrastructure/bootstrap/account.tfvars`. Git ignores that file.

```hcl
account_id           = "123456789012"
environments         = ["preview", "staging", "production"]
github_repository    = "OWNER@1234/REPOSITORY@5678"
budget_email         = "someone@example.com"
alert_email          = "someone@example.com"
```

- `github_repository` has both names with their IDs. `gh api repos/OWNER/REPOSITORY/actions/oidc/customization/sub` shows it in `sub_claim_prefix`, after `repo:`.
- An account can only have one GitHub OIDC provider. Add `create_github_provider = false` if it already has one.
- `alert_email` gets an email when an alarm goes off on staging or production. AWS sends that address a confirmation email for each of the two alert topics first, and the alerts only arrive after the link in it has been clicked. Nobody gets alerts when it's left out.
- To keep production in its own AWS account, do these steps in both accounts and give each one its own `environments`.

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

For a later change, run `terraform init -reconfigure -backend-config="bucket=$bucket"` and then the same `plan`, check and `apply`.

After a key has been created, wait five minutes before the next deployment. AWS needs that long to accept its alias in permissions.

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

**A ruleset for `main`**, in Settings > Rulesets > New ruleset > Import a ruleset, with [`ruleset.json`](ruleset.json). It only allows changes through a pull request that has passed every check, and it blocks force pushes.

**Updates**: install the Renovate app on the repository. It reads `renovate.json` and waits until a release is 7 days old.

## 3. Stripe

Every environment needs its own Stripe sandbox. Without one it still runs, but it answers every webhook with a 400.

Create the sandbox in the Stripe Dashboard and open its [retry settings](https://dashboard.stripe.com/revenue_recovery/retries). When all retries for a payment fail, the subscription should be canceled.

Each script below asks for a key of that sandbox without showing it, and refuses anything that isn't a sandbox key. A key with only the right permissions comes from **Create secret key** on the API keys page, and then **Assign permissions to your key**:

| Script | Permissions of the key |
| --- | --- |
| `create-catalog` | Write for Products, Prices and the features of Entitlements (`product_write`, `plan_write`, `feature_write`) |
| `save-stripe-key` | Read for Subscriptions, Entitlements, Invoices, Test Clocks, and Charges and Refunds (`subscription_read`, `entitlement_read`, `invoice_read`, `billing_clock_read`, `charge_read`) |
| `connect-stripe` | Write for Webhook Endpoints (`webhook_write`) |

Run them in this order. The last two also need AWS.

```sh
docker compose run --rm create-catalog

eval "$(aws configure export-credentials --format env)"
docker compose run --rm save-stripe-key staging
docker compose run --rm connect-stripe staging https://abc123.execute-api.us-east-1.amazonaws.com
```

- `create-catalog` creates the products, prices and features from `backend/src/evergreen/domain/plans.py`. When it runs again, it only changes what is different.
- `save-stripe-key` saves the key that the processor uses to ask Stripe for the latest subscription. It tries all five permissions and says which one is missing, and it doesn't accept a key that can do everything. Until there is a key, the processor doesn't start and events end up in the dead-letter queue after 3 tries.
- `connect-stripe` needs the address of the environment, which GitHub shows on the environment's deployment. It creates the webhook endpoint with the events and the API version from the code, saves the signing secret in SSM, and removes the endpoint that the environment had before. Run it again after the events or the API version have changed.

For a preview, use `preview` and the address of that preview. All previews share one key and one signing secret, so only the one that was connected last accepts webhooks.
