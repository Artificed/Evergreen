locals {
  distributions          = "arn:aws:cloudfront::${var.account_id}:distribution/*"
  origin_access_controls = "arn:aws:cloudfront::${var.account_id}:origin-access-control/*"

  page_buckets = {
    for environment, pattern in local.name_patterns : environment => "arn:aws:s3:::${pattern}page-${var.account_id}-us-east-1-an"
  }

  site_read_actions = {
    distributions = [
      "cloudfront:GetDistribution",
      "cloudfront:ListTagsForResource",
    ]
    edge_functions = [
      "cloudfront:DescribeFunction",
      "cloudfront:GetFunction",
      "cloudfront:ListTagsForResource",
    ]
    page_buckets = [
      "s3:GetAccelerateConfiguration",
      "s3:GetBucketAcl",
      "s3:GetBucketCORS",
      "s3:GetBucketLogging",
      "s3:GetBucketObjectLockConfiguration",
      "s3:GetBucketPolicy",
      "s3:GetBucketPublicAccessBlock",
      "s3:GetBucketRequestPayment",
      "s3:GetBucketTagging",
      "s3:GetBucketVersioning",
      "s3:GetBucketWebsite",
      "s3:GetEncryptionConfiguration",
      "s3:GetLifecycleConfiguration",
      "s3:GetReplicationConfiguration",
      "s3:ListBucket",
      "s3:ListTagsForResource",
    ]
  }
}

data "aws_iam_policy_document" "deploy_site" {
  #checkov:skip=CKV_AWS_356:CloudFront only accepts all resources when something is created
  for_each = var.environments

  statement {
    sid = "CreatingOnlyAcceptsAllResources"
    actions = [
      "cloudfront:CreateDistribution",
      "cloudfront:CreateFunction",
    ]
    resources = ["*"]

    condition {
      test     = "StringLike"
      variable = "aws:RequestTag/Environment"
      values   = [local.environment_tags[each.key]]
    }
  }

  statement {
    sid = "DistributionsHaveRandomIdsSoTheTagDecides"
    actions = concat(each.key == "preview" ? ["cloudfront:DeleteDistribution"] : [], [
      "cloudfront:UpdateDistribution",
    ])
    resources = [local.distributions]

    condition {
      test     = "StringLike"
      variable = "aws:ResourceTag/Environment"
      values   = [local.environment_tags[each.key]]
    }
  }

  statement {
    sid       = "TagDistributionsWithRandomIds"
    actions   = ["cloudfront:TagResource", "cloudfront:UntagResource"]
    resources = [local.distributions]

    dynamic "condition" {
      for_each = toset(["aws:RequestTag/Environment", "aws:ResourceTag/Environment"])

      content {
        test     = "StringLikeIfExists"
        variable = condition.key
        values   = [local.environment_tags[each.key]]
      }
    }
  }

  statement {
    sid       = "ReadDistributionsWithRandomIds"
    actions   = local.site_read_actions.distributions
    resources = [local.distributions]

    condition {
      test     = "StringLikeIfExists"
      variable = "aws:ResourceTag/Environment"
      values   = [local.environment_tags[each.key]]
    }
  }

  statement {
    sid = "ManageEdgeFunctions"
    actions = concat(local.site_read_actions.edge_functions, [
      "cloudfront:DeleteFunction",
      "cloudfront:PublishFunction",
      "cloudfront:TagResource",
      "cloudfront:UntagResource",
      "cloudfront:UpdateFunction",
    ])
    resources = ["arn:aws:cloudfront::${var.account_id}:function/${local.name_patterns[each.key]}"]
  }

  statement {
    sid       = "CreatingOriginAccessControlsOnlyAcceptsAllResources"
    actions   = ["cloudfront:CreateOriginAccessControl"]
    resources = ["*"]
  }

  statement {
    sid = "OriginAccessControlsCanOnlyBeDeletedWhenNobodyUsesThem"
    actions = [
      "cloudfront:DeleteOriginAccessControl",
      "cloudfront:GetOriginAccessControl",
    ]
    resources = [local.origin_access_controls]
  }

  statement {
    sid = "ManageThePageBucket"
    actions = concat(local.site_read_actions.page_buckets, each.key == "preview" ? ["s3:DeleteBucket", "s3:ListBucketVersions"] : [], [
      "s3:CreateBucket",
      "s3:DeleteBucketPolicy",
      "s3:PutBucketPolicy",
      "s3:PutBucketPublicAccessBlock",
      "s3:PutBucketTagging",
      "s3:TagResource",
      "s3:UntagResource",
    ])
    resources = [local.page_buckets[each.key]]
  }

  statement {
    sid       = "UploadThePage"
    actions   = concat(each.key == "preview" ? ["s3:DeleteObject", "s3:DeleteObjectVersion"] : [], ["s3:PutObject"])
    resources = ["${local.page_buckets[each.key]}/*"]
  }
}

resource "aws_iam_policy" "deploy_site" {
  for_each = var.environments

  name        = "evergreen-deploy-site-${each.key}"
  description = "What the pipeline can do with the site of ${each.key}."
  policy      = data.aws_iam_policy_document.deploy_site[each.key].json
}

resource "aws_iam_role_policy_attachment" "deploy_site" {
  for_each = var.environments

  role       = aws_iam_role.deploy[each.key].name
  policy_arn = aws_iam_policy.deploy_site[each.key].arn
}

data "aws_iam_policy_document" "drift_site" {
  statement {
    sid       = "ReadDistributionsWithRandomIds"
    actions   = concat(local.site_read_actions.distributions, ["cloudfront:GetOriginAccessControl"])
    resources = [local.distributions, local.origin_access_controls]
  }

  statement {
    sid       = "ReadEdgeFunctions"
    actions   = local.site_read_actions.edge_functions
    resources = ["arn:aws:cloudfront::${var.account_id}:function/evergreen-*"]
  }

  statement {
    sid       = "ReadPageBuckets"
    actions   = local.site_read_actions.page_buckets
    resources = values(local.page_buckets)
  }

  statement {
    sid       = "ReadFirewalls"
    actions   = local.firewall_read_actions
    resources = ["arn:aws:wafv2:${local.regional}:global/webacl/evergreen-*/*"]
  }

  statement {
    sid       = "PlansOnlyAcceptAllResources"
    actions   = ["pricingplanmanager:GetSubscription"]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "drift_site" {
  name   = "read-site"
  role   = aws_iam_role.drift.id
  policy = data.aws_iam_policy_document.drift_site.json
}
