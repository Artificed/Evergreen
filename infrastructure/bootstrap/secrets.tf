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
