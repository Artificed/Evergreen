#!/usr/bin/env bash
set -euo pipefail

environment=$1
export release=$2

find_version() {
  local version
  version=$(aws lambda list-versions-by-function --function-name "$1" --output text \
    --query "Versions[?Environment.Variables.RELEASE=='$release' && Version!='\$LATEST'].[Version]" \
    | sort -n | tail -n 1)
  if [ -n "$version" ]; then
    echo "$1 $version"
  else
    echo "$1 has no version of $release" >&2
  fi
}

roll_back() {
  aws lambda update-alias --function-name "$1" --name live --function-version "$2" \
    --routing-config 'AdditionalVersionWeights={}' --query FunctionVersion --output text > /dev/null
  echo "$1 runs version $2"
}
export -f find_version roll_back

versions=$(aws lambda list-functions --output text \
  --query "Functions[?starts_with(FunctionName, 'evergreen-$environment-')].FunctionName" \
  | xargs -r -n 1 -P 8 bash -euo pipefail -c 'find_version "$@"' _)

if [ -z "$versions" ]; then
  echo "There is no release $release in $environment. It has to be the full commit." >&2
  exit 1
fi

xargs -n 2 -P 8 bash -euo pipefail -c 'roll_back "$@"' _ <<< "$versions"
