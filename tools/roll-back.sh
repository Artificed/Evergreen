#!/usr/bin/env bash
set -euo pipefail

environment=$1
export release=$2

roll_back() {
  local version
  version=$(aws lambda list-versions-by-function --function-name "$1" --output text \
    --query "Versions[?Environment.Variables.RELEASE=='$release' && Version!='\$LATEST'].Version")
  if [ -z "$version" ]; then
    echo "$1 has no version of $release"
    return
  fi
  aws lambda update-alias --function-name "$1" --name live --function-version "$version" \
    --routing-config 'AdditionalVersionWeights={}' --query FunctionVersion --output text > /dev/null
  echo "$1 runs version $version"
}
export -f roll_back

aws lambda list-functions --output text \
  --query "Functions[?starts_with(FunctionName, 'evergreen-$environment-')].FunctionName" \
  | xargs -n 1 -P 8 bash -euo pipefail -c 'roll_back "$@"' _
