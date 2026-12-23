locals {
  page = "page"
  api  = "api"

  managed_policies = {
    caching_optimized             = "658327ea-f89d-4fab-a63d-7e88639e58f6"
    caching_disabled              = "4135ea2d-6df8-44a3-9df3-4b5a84be39ad"
    all_viewer_except_host_header = "b689b0a8-53d0-40ab-baf2-68738e2966ac"
  }

  edge    = "${var.artifacts}/edge"
  headers = jsonencode(jsondecode(file("${local.edge}/security-headers.json")))
}

resource "random_password" "origin" {
  for_each = toset([for version in [var.origin_secret_version, var.origin_secret_version + 1] : tostring(version)])

  length  = 64
  special = false
}

resource "aws_s3_bucket" "page" {
  #checkov:skip=CKV_AWS_18:The files are public, so nobody has to know who reads them
  #checkov:skip=CKV_AWS_21:Every file can be built again from its commit
  #checkov:skip=CKV_AWS_144:Everything runs in one region
  #checkov:skip=CKV_AWS_145:The files are public, and S3 already encrypts them with a key that AWS manages
  #checkov:skip=CKV2_AWS_61:A page that is still open needs the files of its own release
  #checkov:skip=CKV2_AWS_62:Nothing has to react when a file changes
  bucket           = "${var.name}-page-${var.account_id}-us-east-1-an"
  bucket_namespace = "account-regional"
  force_destroy    = !var.protected
}

resource "aws_s3_bucket_public_access_block" "page" {
  bucket                  = aws_s3_bucket.page.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

data "aws_iam_policy_document" "page" {
  statement {
    sid       = "OnlyThisSiteReadsTheFiles"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.page.arn}/*"]

    principals {
      type        = "Service"
      identifiers = ["cloudfront.amazonaws.com"]
    }

    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [aws_cloudfront_distribution.this.arn]
    }
  }

  statement {
    sid       = "RefuseUnencryptedConnections"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.page.arn, "${aws_s3_bucket.page.arn}/*"]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "page" {
  bucket = aws_s3_bucket.page.id
  policy = data.aws_iam_policy_document.page.json

  depends_on = [aws_s3_bucket_public_access_block.page]
}

resource "aws_cloudfront_origin_access_control" "page" {
  name                              = "${var.name}-page"
  description                       = "Signs what CloudFront asks the bucket of ${var.name} for."
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

resource "aws_cloudfront_function" "page_address" {
  name    = "${var.name}-page-address"
  comment = "Every address without a file leads to the page."
  runtime = "cloudfront-js-2.0"
  code    = file("${local.edge}/page-address.js")
}

resource "aws_cloudfront_function" "page_headers" {
  name    = "${var.name}-page-headers"
  comment = "Adds the security headers to the page."
  runtime = "cloudfront-js-2.0"
  code    = "const headers = ${local.headers};\n\n${file("${local.edge}/page-headers.js")}"
}

resource "aws_cloudfront_function" "visitor_address" {
  name    = "${var.name}-visitor-address"
  comment = "Tells the API who is asking."
  runtime = "cloudfront-js-2.0"
  code    = file("${local.edge}/visitor-address.js")
}

resource "aws_cloudfront_distribution" "this" {
  #checkov:skip=CKV_AWS_68:The firewall is only turned on for the security test, because it has a monthly price
  #checkov:skip=CKV_AWS_86:API Gateway already logs every request to the API, and this log would hold the addresses of visitors
  #checkov:skip=CKV_AWS_174:CloudFront decides the TLS versions of its own address
  #checkov:skip=CKV_AWS_310:Everything runs in one region
  #checkov:skip=CKV_AWS_374:The demo is open to every country
  #checkov:skip=CKV2_AWS_32:A function adds the headers, because policies can't be kept apart by environment
  #checkov:skip=CKV2_AWS_42:The site has no domain of its own
  #checkov:skip=CKV2_AWS_47:Nothing here runs Java
  comment             = var.name
  enabled             = true
  is_ipv6_enabled     = true
  http_version        = "http2and3"
  default_root_object = "index.html"
  web_acl_id          = var.firewall_arn

  origin {
    origin_id                = local.page
    domain_name              = aws_s3_bucket.page.bucket_regional_domain_name
    origin_access_control_id = aws_cloudfront_origin_access_control.page.id
  }

  origin {
    origin_id          = local.api
    domain_name        = trimprefix(var.api_url, "https://")
    connection_timeout = 3

    custom_header {
      name  = "x-origin-secret"
      value = random_password.origin[var.origin_secret_version].result
    }

    custom_origin_config {
      http_port                = 80
      https_port               = 443
      origin_keepalive_timeout = 60
      origin_protocol_policy   = "https-only"
      origin_ssl_protocols     = ["TLSv1.2"]
    }
  }

  default_cache_behavior {
    target_origin_id       = local.page
    viewer_protocol_policy = "redirect-to-https"
    allowed_methods        = ["GET", "HEAD"]
    cached_methods         = ["GET", "HEAD"]
    cache_policy_id        = local.managed_policies.caching_optimized
    compress               = true

    function_association {
      event_type   = "viewer-request"
      function_arn = aws_cloudfront_function.page_address.arn
    }

    function_association {
      event_type   = "viewer-response"
      function_arn = aws_cloudfront_function.page_headers.arn
    }
  }

  ordered_cache_behavior {
    path_pattern             = "/v1/*"
    target_origin_id         = local.api
    viewer_protocol_policy   = "https-only"
    allowed_methods          = ["DELETE", "GET", "HEAD", "OPTIONS", "PATCH", "POST", "PUT"]
    cached_methods           = ["GET", "HEAD"]
    cache_policy_id          = local.managed_policies.caching_disabled
    origin_request_policy_id = local.managed_policies.all_viewer_except_host_header

    function_association {
      event_type   = "viewer-request"
      function_arn = aws_cloudfront_function.visitor_address.arn
    }
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    cloudfront_default_certificate = true
  }
}
