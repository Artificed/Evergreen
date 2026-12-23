#!/usr/bin/env bash
set -euo pipefail

jq -r '
  def cents: (. // "0" | tonumber * 100 | round);
  def dollars: "$\(. / 100 | floor).\(. % 100 + 100 | tostring | .[1:])";

  (.past_total_monthly_cost | cents) as $before
  | (.total_monthly_cost | cents) as $after
  | (if $after == $before then
      "The monthly AWS cost stays at about \($after | dollars), without what is paid per use."
    else
      "This \(if $after > $before then "adds" else "saves" end) about \($after - $before | fabs | dollars) a month on AWS, "
      + "\($after | dollars) instead of \($before | dollars), without what is paid per use."
    end) as $text
  | "change=\(if $after == $before then "no" else "yes" end)", "text=\($text)"
' "$1"
