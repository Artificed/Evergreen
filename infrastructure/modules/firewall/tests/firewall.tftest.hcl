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
    condition     = length(distinct([for rule in aws_wafv2_web_acl.this.rule : rule.priority])) == length(aws_wafv2_web_acl.this.rule)
    error_message = "Every rule needs its own place in the order."
  }
}

run "one_address_cant_flood_the_site" {
  command = apply

  assert {
    condition = [
      for rule in aws_wafv2_web_acl.this.rule : [
        length(flatten(rule.action[*].block)),
        rule.statement[0].rate_based_statement[0].aggregate_key_type,
        rule.statement[0].rate_based_statement[0].limit,
      ] if rule.name == "too-many-requests"
    ] == [[1, "IP", 2000]]
    error_message = "Too many requests from one address have to be blocked."
  }
}

run "aws_decides_what_an_attack_looks_like" {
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
    error_message = "The groups have to block and not only count."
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
    error_message = "AWS shows samples of real requests, and those can't have a login in them."
  }
}
