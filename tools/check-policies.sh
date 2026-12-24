#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

check() {
  local address=$1 kind=$2 resource=$3 policy=$4 findings
  if [ -z "$policy" ]; then
    echo "::error::$address can't be checked before it exists, so build its ARNs from names."
    return 1
  fi
  findings=$(aws accessanalyzer validate-policy --region us-east-1 --output text \
    --policy-type "$kind" ${resource:+--validate-policy-resource-type "$resource"} --policy-document "$policy" \
    --query "findings[?findingType=='ERROR' || findingType=='SECURITY_WARNING'].[issueCode, findingDetails]")
  if [ -n "$findings" ]; then
    echo "::error::$address: $findings"
    return 1
  fi
}
export -f check

terraform -chdir="$1" show -json change.tfplan | jq -j '
  .resource_changes[]
  | . as {$address, $type, change: {$after, $after_unknown}}
  | select($after)
  | if $type == "aws_iam_role" then ["RESOURCE_POLICY", "AWS::IAM::AssumeRolePolicyDocument", "assume_role_policy"]
    elif $type | test("^aws_iam_(role_)?policy$") then ["IDENTITY_POLICY", "", "policy"]
    elif $type == "aws_s3_bucket_policy" and $after.policy then ["RESOURCE_POLICY", "AWS::S3::Bucket", "policy"]
    elif $type | test("^aws_(kms_key|sns_topic_policy|sqs_queue_policy)$") then ["RESOURCE_POLICY", "", "policy"]
    else empty end
  | [$address, .[0], .[1], $after[.[2]] // ""] | join("\u0000") + "\u0000"' \
  | xargs -0 -r -n 4 -P 8 bash -euo pipefail -c 'check "$@"' _
