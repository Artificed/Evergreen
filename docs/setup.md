# Setup

These steps are done once. After that, every change goes through the pipeline.

## 1. AWS

The pipeline can't create the things it needs to log in, so `infrastructure/bootstrap` is applied by hand. It creates the state bucket, one deploy role for each environment, the read-only drift role and a budget alert.

Save the values in `infrastructure/bootstrap/account.tfvars`. Git ignores that file.

```hcl
account_id           = "123456789012"
environments         = ["preview", "staging", "production"]
github_repository    = "OWNER@1234/REPOSITORY@5678"
budget_email         = "someone@example.com"
```

- `github_repository` has both names with their IDs. `gh api repos/OWNER/REPOSITORY/actions/oidc/customization/sub` shows it in `sub_claim_prefix`, after `repo:`.
- An account can only have one GitHub OIDC provider. Add `create_github_provider = false` if it already has one.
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
