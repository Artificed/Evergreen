ephemeral "random_password" "webhook_secret" {
  for_each = var.environments

  length  = 64
  special = false
}

resource "aws_ssm_parameter" "webhook_secret" {
  for_each = var.environments

  name             = "/evergreen/${each.key}/stripe/webhook-secret"
  description      = "Signing secret of the Stripe webhook. It is random until backend/scripts/connect_stripe.py saves the real one."
  type             = "SecureString"
  key_id           = aws_kms_alias.data[local.groups[each.key]].name
  value_wo         = ephemeral.random_password.webhook_secret[each.key].result
  value_wo_version = 1
}

resource "aws_ssm_parameter" "processor_key" {
  for_each = var.environments

  name             = "/evergreen/${each.key}/stripe/processor-key"
  description      = "Restricted key that the processor reads from Stripe with. The processor can't start until backend/scripts/save_stripe_key.py saves the real one."
  type             = "SecureString"
  key_id           = aws_kms_alias.data[local.groups[each.key]].name
  value_wo         = "not saved yet"
  value_wo_version = 1
}

resource "aws_ssm_parameter" "api_key" {
  for_each = var.environments

  name             = "/evergreen/${each.key}/stripe/api-key"
  description      = "Restricted key that the API and the cleanup use Stripe with. They work without Stripe until backend/scripts/save_stripe_key.py saves the real one."
  type             = "SecureString"
  key_id           = aws_kms_alias.data[local.groups[each.key]].name
  value_wo         = "not saved yet"
  value_wo_version = 1
}

resource "aws_ssm_parameter" "refunder_key" {
  for_each = var.environments

  name             = "/evergreen/${each.key}/stripe/refunder-key"
  description      = "Restricted key that only the refunder gives money back with. Approved refunds wait until backend/scripts/save_stripe_key.py saves the real one."
  type             = "SecureString"
  key_id           = aws_kms_alias.data[local.groups[each.key]].name
  value_wo         = "not saved yet"
  value_wo_version = 1
}

ephemeral "random_password" "visitor_secret" {
  for_each = var.environments

  length  = 64
  special = false
}

resource "aws_ssm_parameter" "visitor_secret" {
  for_each = var.environments

  name             = "/evergreen/${each.key}/visitor-secret"
  description      = "Turns the address of a visitor into a code, so the table never holds the address itself."
  type             = "SecureString"
  key_id           = aws_kms_alias.data[local.groups[each.key]].name
  value_wo         = ephemeral.random_password.visitor_secret[each.key].result
  value_wo_version = 1
}
