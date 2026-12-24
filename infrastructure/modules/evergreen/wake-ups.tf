locals {
  wake_ups          = "${local.name}-wake-ups"
  wake_ups_role_arn = "arn:aws:iam::${var.account_id}:role/${local.wake_ups}"
  watcher_arn       = "arn:aws:lambda:us-east-1:${var.account_id}:function:${local.name}-watcher:live"
}

resource "aws_scheduler_schedule_group" "wake_ups" {
  name = local.wake_ups
}

data "aws_iam_policy_document" "wake_ups_trust" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [var.account_id]
    }

    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = ["arn:aws:scheduler:us-east-1:${var.account_id}:schedule-group/${local.wake_ups}"]
    }
  }
}

data "aws_iam_policy_document" "wake_ups" {
  source_policy_documents = [data.aws_iam_policy_document.keep_failures.json]

  statement {
    sid       = "StartTheWatcher"
    actions   = ["lambda:InvokeFunction"]
    resources = [local.watcher_arn]
  }

  statement {
    sid       = "FinishWhatStartedWithoutTheAlias"
    actions   = ["lambda:InvokeFunction"]
    resources = [trimsuffix(local.watcher_arn, ":live")]
  }
}

resource "aws_iam_role" "wake_ups" {
  name                 = local.wake_ups
  assume_role_policy   = data.aws_iam_policy_document.wake_ups_trust.json
  permissions_boundary = "arn:aws:iam::${var.account_id}:policy/${local.boundary}"
}

resource "aws_iam_role_policy" "wake_ups" {
  name   = "permissions"
  role   = aws_iam_role.wake_ups.id
  policy = data.aws_iam_policy_document.wake_ups.json
}
