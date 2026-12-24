mock_provider "aws" {}

variables {
  name        = "evergreen-test"
  login_paths = ["/v1/demo/session", "/v1/session/refresh"]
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

run "one_address_cant_use_up_the_logins_of_everybody" {
  command = apply

  assert {
    condition = [
      for rule in aws_wafv2_web_acl.this.rule : [
        length(flatten(rule.action[*].block)),
        rule.statement[0].rate_based_statement[0].aggregate_key_type,
        rule.statement[0].rate_based_statement[0].limit,
      ] if rule.name == "too-many-logins"
    ] == [[1, "IP", 100]]
    error_message = "Too many logins from one address have to be blocked."
  }

  assert {
    condition = toset(flatten([
      for rule in aws_wafv2_web_acl.this.rule : [
        for statement in rule.statement[0].rate_based_statement[0].scope_down_statement[0].or_statement[0].statement :
        statement.byte_match_statement[0].search_string if statement.byte_match_statement[0].positional_constraint == "EXACTLY"
      ] if rule.name == "too-many-logins"
    ])) == toset(var.login_paths)
    error_message = "Only the login addresses count for this rule."
  }

  assert {
    condition = alltrue(flatten([
      for rule in aws_wafv2_web_acl.this.rule : [
        for statement in rule.statement[0].rate_based_statement[0].scope_down_statement[0].or_statement[0].statement :
        [for change in statement.byte_match_statement[0].text_transformation : change.type] == ["URL_DECODE"]
      ] if rule.name == "too-many-logins"
    ]))
    error_message = "/v1/%73ession/refresh is the same address as /v1/session/refresh."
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
