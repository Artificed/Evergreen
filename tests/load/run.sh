#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."

copy=pr-0
rate=$1
seconds=$2
fault=$3
run=$(($(date +%s) / 60))
customers=$((rate * seconds / 5))
sent=$(mktemp)
passed=yes

script() {
  PYTHONPATH=backend/src uv run --project backend --locked python "tests/load/$1.py" "$copy" "$run" "$customers" "${@:2}"
}

script seed_customers

if [ "$fault" != nothing ]; then
  template=$(aws fis list-experiment-templates --query "experimentTemplates[?tags.Name=='$fault'].id" --output text)
  experiment=$(aws fis start-experiment --experiment-template-id "$template" --query experiment.id --output text)
fi

WEBHOOK_SECRET=$(aws ssm get-parameter --name /evergreen/preview/stripe/webhook-secret --with-decryption \
  --query Parameter.Value --output text)
export WEBHOOK_SECRET
k6 run --quiet --env FAULT="$fault" --env RATE="$rate" --env RUN="$run" --env SECONDS="$seconds" \
  --env SUMMARY="$sent" --env WEBHOOK_URL="$API_URL/webhooks/stripe" tests/load/webhooks.js || passed=no

report=$(mktemp)
if [ "$fault" != nothing ]; then
  times=$(aws fis get-experiment --id "$experiment" --query 'experiment.[startTime, endTime, state.status]' --output text)
  printf '%s: %s\n\n' "$fault" "${times//$'\t'/, }" > "$report"
fi
script load_report "$sent" >> "$report" || passed=no
tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}" < "$report"

[ "$passed" = yes ]
