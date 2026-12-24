mock_provider "aws" {}

variables {
  name = "evergreen-test"
}

run "the_rules_fit_into_the_free_plan" {
  command = apply

  assert {
    condition     = length(aws_wafv2_web_acl.this.rule) <= 5
    error_message = "CloudFront's free plan includes 5 rules."
  }

  assert {
    condition = alltrue(flatten([
      for rule in aws_wafv2_web_acl.this.rule : [
        for limit in rule.statement[0].rate_based_statement : limit.evaluation_window_sec == 300 && length(limit.scope_down_statement) == 0
      ]
    ]))
    error_message = "The free plan only allows rate limits over 5 minutes and without a scope-down statement."
  }

  assert {
    condition     = length(distinct([for rule in aws_wafv2_web_acl.this.rule : rule.priority])) == length(aws_wafv2_web_acl.this.rule)
    error_message = "Every rule needs its own priority."
  }
}

run "rate_limits_block" {
  command = apply

  assert {
    condition = toset([
      for rule in aws_wafv2_web_acl.this.rule : rule.name
      if length(rule.statement[0].rate_based_statement) == 1 && length(flatten(rule.action[*].block)) == 1
    ]) == toset(["too-many-requests", "too-many-requests-to-one-path"])
    error_message = "Both rate limits have to block."
  }
}

run "requests_are_counted_by_address_and_path" {
  command = apply

  assert {
    condition = flatten([
      for rule in aws_wafv2_web_acl.this.rule : [
        for key in rule.statement[0].rate_based_statement[0].custom_key : [
          length(key.ip) == 1 ? "address" : "",
          [for path in key.uri_path : [for change in path.text_transformation : change.type]],
        ]
      ] if rule.name == "too-many-requests-to-one-path"
    ]) == ["address", "", "URL_DECODE"]
    error_message = "The path has to be decoded, otherwise /v1/%73ession/refresh has a limit of its own."
  }
}

run "managed_rule_groups_block" {
  command = apply

  assert {
    condition = toset(flatten([
      for rule in aws_wafv2_web_acl.this.rule : [
        for group in rule.statement[0].managed_rule_group_statement : group.name if length(flatten(rule.override_action[*].none)) == 1
      ]
      ])) == toset([
      "AWSManagedRulesAmazonIpReputationList",
      "AWSManagedRulesCommonRuleSet",
      "AWSManagedRulesKnownBadInputsRuleSet",
    ])
    error_message = "All three managed rule groups have to block."
  }
}

run "tokens_stay_out_of_the_samples" {
  command = apply

  assert {
    condition = flatten([
      for protection in aws_wafv2_web_acl.this.data_protection_config[0].data_protection : [
        for field in protection.field : [protection.action, field.field_type, sort(field.field_keys)]
      ]
    ]) == ["SUBSTITUTION", "SINGLE_HEADER", "authorization", "cookie"]
    error_message = "Sampled requests can't show the authorization header or the cookies."
  }
}
