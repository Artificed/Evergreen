#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../dist/page"

aws s3 cp assets "s3://$1/assets" --recursive --only-show-errors \
  --cache-control "public, max-age=31536000, immutable"
aws s3 cp . "s3://$1" --recursive --only-show-errors --exclude "assets/*" \
  --cache-control no-cache
