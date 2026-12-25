locals {
  rows = {
    api = {
      CountDemoAccounts       = { actions = ["dynamodb:UpdateItem"], keys = ["LIMIT#DEMO#*"] }
      FindCustomersByStripeId = { actions = ["dynamodb:GetItem"], keys = ["STRIPE#*"] }
      ReadCustomers           = { actions = ["dynamodb:BatchGetItem", "dynamodb:GetItem", "dynamodb:Query"], keys = ["CUSTOMER#*"] }
      ReadHealth              = { actions = ["dynamodb:GetItem", "dynamodb:Query"], keys = ["HEALTH", "RECONCILIATION"] }
      ReserveAssistantBudget  = { actions = ["dynamodb:UpdateItem"], keys = ["LIMIT#ASSISTANT#*"] }
      SaveCustomers           = { actions = ["dynamodb:PutItem"], keys = ["CUSTOMER#*", "OUTBOX#*", "STRIPE#*"], in_transaction = true }
      SavePlanChanges         = { actions = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"], keys = ["CHANGE#*"] }
      UpdateQuestions         = { actions = ["dynamodb:UpdateItem"], keys = ["CUSTOMER#*"], in_transaction = true }
    }
    assistant = {
      ReadCustomers          = { actions = ["dynamodb:Query"], keys = ["CUSTOMER#*"] }
      ReadQuestions          = { actions = ["dynamodb:GetItem"], keys = ["CUSTOMER#*"] }
      ReleaseAssistantBudget = { actions = ["dynamodb:UpdateItem"], keys = ["LIMIT#ASSISTANT#*"] }
      SaveSteps              = { actions = ["dynamodb:PutItem"], keys = ["CUSTOMER#*", "OUTBOX#*"], in_transaction = true }
      UpdateQuestions        = { actions = ["dynamodb:UpdateItem"], keys = ["CUSTOMER#*"], in_transaction = true }
    }
    canary = {
      UseCanaryAccount = { actions = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"], keys = ["CANARY"] }
    }
    notifier = {
      ReadCustomers = { actions = ["dynamodb:Query"], keys = ["CUSTOMER#*"] }
      SaveSteps     = { actions = ["dynamodb:PutItem"], keys = ["CUSTOMER#*", "OUTBOX#*"], in_transaction = true }
    }
    processor = {
      CountExperiments     = { actions = ["dynamodb:UpdateItem"], keys = ["CUSTOMER#*"], in_transaction = true }
      MarkEvents           = { actions = ["dynamodb:UpdateItem"], keys = ["EVENT#*"] }
      ReadCustomers        = { actions = ["dynamodb:Query"], keys = ["CUSTOMER#*"] }
      ReadEventsAndLookups = { actions = ["dynamodb:GetItem"], keys = ["EVENT#*", "STRIPE#*"] }
      SaveChanges          = { actions = ["dynamodb:PutItem"], keys = ["CUSTOMER#*", "OUTBOX#*"], in_transaction = true }
    }
    reconciler = {
      ListCustomers   = { actions = ["dynamodb:Query"], keys = ["CUSTOMERS"], in_index = true }
      LookForRows     = { actions = ["dynamodb:GetItem"], keys = ["CUSTOMER#*", "STRIPE#*"] }
      ReadCustomers   = { actions = ["dynamodb:Query"], keys = ["CUSTOMER#*"] }
      SaveCorrections = { actions = ["dynamodb:PutItem"], keys = ["CUSTOMER#*", "OUTBOX#*", "RECONCILIATION", "STRIPE#*"], in_transaction = true }
    }
    refunder = {
      FinishRefunds = { actions = ["dynamodb:PutItem"], keys = ["CUSTOMER#*"], in_transaction = true }
      ReadCustomers = { actions = ["dynamodb:Query"], keys = ["CUSTOMER#*"] }
      ReadRefunds   = { actions = ["dynamodb:GetItem"], keys = ["CUSTOMER#*"] }
    }
    reminder = {
      ReadCustomers = { actions = ["dynamodb:Query"], keys = ["CUSTOMER#*"] }
      SaveSteps     = { actions = ["dynamodb:PutItem"], keys = ["CUSTOMER#*", "OUTBOX#*"], in_transaction = true }
    }
    reporter = {
      SaveTheHealth = { actions = ["dynamodb:PutItem"], keys = ["HEALTH"] }
    }
    timer = {
      ReadCustomers = { actions = ["dynamodb:Query"], keys = ["CUSTOMER#*"] }
      SaveWaits     = { actions = ["dynamodb:PutItem", "dynamodb:UpdateItem"], keys = ["WAIT#*"] }
    }
    watcher = {
      EndWaits      = { actions = ["dynamodb:Query", "dynamodb:UpdateItem"], keys = ["WAIT#*"] }
      ReadCustomers = { actions = ["dynamodb:Query"], keys = ["CUSTOMER#*"] }
    }
    webhook = {
      StoreEvents = { actions = ["dynamodb:UpdateItem"], keys = ["EVENT#*"] }
    }
  }

  secrets = {
    api        = { name = "Secrets", arns = local.api_secret_arns }
    canary     = { name = "TheSigningSecret", arns = [local.webhook_secret_arn] }
    cleanup    = { name = "TheStripeKey", arns = [local.api_key_arn] }
    collector  = { name = "TheStripeKey", arns = [local.api_key_arn] }
    processor  = { name = "TheStripeKey", arns = [local.processor_key_arn] }
    reconciler = { name = "TheStripeKey", arns = [local.processor_key_arn] }
    refunder   = { name = "TheStripeKey", arns = [local.refunder_key_arn] }
    webhook    = { name = "TheSigningSecret", arns = [local.webhook_secret_arn] }
  }
}

data "aws_iam_policy_document" "use_rows" {
  for_each = local.rows

  dynamic "statement" {
    for_each = each.value

    content {
      sid       = statement.key
      actions   = statement.value.actions
      resources = [try(statement.value.in_index, false) ? module.table.lists_arn : module.table.arn]

      condition {
        test     = "ForAllValues:StringLike"
        variable = "dynamodb:LeadingKeys"
        values   = statement.value.keys
      }

      condition {
        test     = "Null"
        variable = "dynamodb:LeadingKeys"
        values   = ["false"]
      }

      dynamic "condition" {
        for_each = try(statement.value.in_transaction, false) ? ["TransactWriteItems"] : []

        content {
          test     = "ForAnyValue:StringEquals"
          variable = "dynamodb:EnclosingOperation"
          values   = [condition.value]
        }
      }
    }
  }
}

data "aws_iam_policy_document" "decrypt_table" {
  statement {
    sid       = "DecryptTable"
    actions   = ["kms:Decrypt"]
    resources = [data.aws_kms_key.data.arn]

    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["dynamodb.us-east-1.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "kms:EncryptionContext:aws:dynamodb:tableName"
      values   = ["${local.name}-app"]
    }
  }
}

data "aws_iam_policy_document" "read_secrets" {
  for_each = local.secrets

  statement {
    sid       = "Read${each.value.name}"
    actions   = ["ssm:GetParameter"]
    resources = each.value.arns
  }

  statement {
    sid       = "Decrypt${each.value.name}"
    actions   = ["kms:Decrypt"]
    resources = [data.aws_kms_key.data.arn]

    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["ssm.us-east-1.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "kms:EncryptionContext:PARAMETER_ARN"
      values   = each.value.arns
    }
  }
}
