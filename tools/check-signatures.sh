#!/usr/bin/env bash
set -euo pipefail

keys=$(mktemp)
trap 'rm -f "$keys"' EXIT

tries=0
until gh attestation trusted-root > "$keys"; do
  (( ++tries < 4 )) || exit 1
  sleep "$(( tries * 10 ))"
done

find "$1" -type f -print0 | xargs -0 -n 1 -P 8 gh attestation verify \
  --custom-trusted-root "$keys" \
  --repo "$GITHUB_REPOSITORY" \
  --signer-workflow "$GITHUB_REPOSITORY/.github/workflows/release.yml" \
  --source-ref refs/heads/main --source-digest "$GITHUB_SHA" \
  --deny-self-hosted-runners
