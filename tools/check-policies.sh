#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

terraform -chdir="$1" show -json change.tfplan > "$work/plan.json"

unknown=$(jq -r '
  .resource_changes[]?
  | select(.type | test("^aws_(iam_|kms_key$|sns_topic_policy$|sqs_queue_policy$)"))
  | select(.change.after_unknown | .policy? == true or .assume_role_policy? == true)
  | .address' "$work/plan.json")
if [ -n "$unknown" ]; then
  echo "::error::These policies can't be checked before they exist, so build their ARNs from names: ${unknown//$'\n'/, }"
  exit 1
fi

jq '{format_version, terraform_version, planned_values}
  | walk(if type == "object" and has("schema_version") then del(.identity, .identity_schema_version) else . end)' \
  "$work/plan.json" > "$work/policies.json"

checker=(uv run --quiet --project tools --locked --only-group policies)
defaults=$("${checker[@]}" python -c 'import iam_check, pathlib; print(pathlib.Path(iam_check.__file__).parent / "config/default.yaml")')
sed -E \
  -e 's/^(  aws_kms_key): fakeName$/\1: description?fakeName/' \
  -e 's/^(  aws_sqs_queue_policy): fakeQueueUrl$/\1: queue_url?fakeQueueUrl/' \
  "$defaults" > "$work/config.yaml"
"${checker[@]}" tf-policy-validator validate \
  --config "$work/config.yaml" \
  --exclude-resource-types aws_lambda_permission \
  --template-path "$work/policies.json" \
  --region us-east-1
