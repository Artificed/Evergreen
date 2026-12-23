data "aws_iam_policy_document" "read_customers" {
  statement {
    sid       = "ReadCustomers"
    actions   = ["dynamodb:Query"]
    resources = [module.table.arn]

    condition {
      test     = "ForAllValues:StringLike"
      variable = "dynamodb:LeadingKeys"
      values   = ["CUSTOMER#*"]
    }

    condition {
      test     = "Null"
      variable = "dynamodb:LeadingKeys"
      values   = ["false"]
    }
  }

  statement {
    sid       = "OpenTheTable"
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

data "aws_iam_policy_document" "save_steps" {
  source_policy_documents = [data.aws_iam_policy_document.read_customers.json]

  statement {
    sid       = "SaveStepsOnlyInOneTransaction"
    actions   = ["dynamodb:PutItem"]
    resources = [module.table.arn]

    condition {
      test     = "ForAnyValue:StringEquals"
      variable = "dynamodb:EnclosingOperation"
      values   = ["TransactWriteItems"]
    }

    condition {
      test     = "ForAllValues:StringLike"
      variable = "dynamodb:LeadingKeys"
      values   = ["CUSTOMER#*", "OUTBOX#*"]
    }

    condition {
      test     = "Null"
      variable = "dynamodb:LeadingKeys"
      values   = ["false"]
    }
  }
}
