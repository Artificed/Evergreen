#!/usr/bin/env bash
set -euo pipefail

prices='
  def cents: [.. | objects | .base_monthly_cost? // empty | tonumber] | add // 0 | . * 100 | round;
  def dollars: "$\(. / 100 | floor).\(. % 100 + 100 | tostring | .[1:])";
'

jq -rn --slurpfile before "$1" --slurpfile after "$2" "$prices"'
  ($before[0].projects | cents) as $before
  | ($after[0].projects | cents) as $after
  | (if $after == $before then
      "The monthly cost stays at about \($after | dollars) at AWS list prices."
    else
      "This \(if $after > $before then "adds" else "saves" end) about \($after - $before | fabs | dollars) a month at AWS list prices, "
      + "\($after | dollars) instead of \($before | dollars)."
    end) as $text
  | "change=\(if $after == $before then "no" else "yes" end)",
    "text=\($text) It leaves out free tiers and what is paid per use."
'

jq -r "$prices"'
  "| What | Price a month |", "| --- | --- |",
  (.projects[] | .project_name as $project | .resources[] | select(cents > 0) | "| \($project): `\(.name)` | \(cents | dollars) |"),
  "",
  (.projects[] | .project_name as $project | .diagnostics[]? | select(.severity != "info") | "- \($project): \(.severity) in \(.location // "no file"), \(.prefix): \(.message)")
' "$2" | tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}" >&2
