mock_provider "aws" {
  mock_data "aws_iam_policy_document" {
    defaults = {
      json = "{}"
    }
  }

  mock_resource "aws_s3_bucket" {
    defaults = {
      arn                         = "arn:aws:s3:::mock"
      bucket_regional_domain_name = "mock.s3.us-east-1.amazonaws.com"
    }
  }

  mock_resource "aws_cloudfront_function" {
    defaults = {
      arn = "arn:aws:cloudfront::123456789012:function/mock"
    }
  }

  mock_resource "aws_cloudfront_distribution" {
    defaults = {
      arn         = "arn:aws:cloudfront::123456789012:distribution/MOCK"
      domain_name = "mock.cloudfront.net"
    }
  }
}

variables {
  account_id = "123456789012"
  name       = "evergreen-pr-12"
  artifacts  = "./tests/fixtures"
  api_url    = "https://abc123.execute-api.us-east-1.amazonaws.com"
  protected  = false
}

run "names_match_the_deploy_role" {
  command = apply

  assert {
    condition = alltrue([
      for name in [
        aws_s3_bucket.page.bucket,
        aws_cloudfront_origin_access_control.page.name,
        aws_cloudfront_function.page_address.name,
        aws_cloudfront_function.page_headers.name,
        aws_cloudfront_function.visitor_address.name,
      ] : startswith(name, "evergreen-pr-12-")
    ])
    error_message = "Every name has to start with evergreen-pr-12-, otherwise the deploy role can't manage it."
  }
}

run "api_responses_are_not_cached" {
  command = apply

  assert {
    condition     = aws_cloudfront_distribution.this.ordered_cache_behavior[0].cache_policy_id == "4135ea2d-6df8-44a3-9df3-4b5a84be39ad"
    error_message = "CloudFront can't cache the responses of the API, because they belong to one user."
  }
}

run "every_connection_uses_https" {
  command = apply

  assert {
    condition = [
      aws_cloudfront_distribution.this.default_cache_behavior[0].viewer_protocol_policy,
      aws_cloudfront_distribution.this.ordered_cache_behavior[0].viewer_protocol_policy,
    ] == ["redirect-to-https", "https-only"]
    error_message = "The page has to redirect to HTTPS, and the API can only accept HTTPS."
  }

  assert {
    condition = flatten([
      for origin in aws_cloudfront_distribution.this.origin : [
        for settings in origin.custom_origin_config : [settings.origin_protocol_policy, settings.origin_ssl_protocols]
      ]
    ]) == ["https-only", "TLSv1.2"]
    error_message = "CloudFront can only call the API with TLS 1.2."
  }
}

run "only_this_distribution_can_read_the_files" {
  command = apply

  assert {
    condition = [
      for statement in data.aws_iam_policy_document.page.statement :
      [statement.actions, one(statement.principals).identifiers, one(statement.condition).variable, one(statement.condition).values]
      if statement.effect != "Deny"
      ] == [[
        toset(["s3:GetObject"]),
        toset(["cloudfront.amazonaws.com"]),
        "aws:SourceArn",
        tolist(["arn:aws:cloudfront::123456789012:distribution/MOCK"]),
    ]]
    error_message = "Only this distribution can read the files."
  }

  assert {
    condition = alltrue([
      aws_s3_bucket_public_access_block.page.block_public_acls,
      aws_s3_bucket_public_access_block.page.block_public_policy,
      aws_s3_bucket_public_access_block.page.ignore_public_acls,
      aws_s3_bucket_public_access_block.page.restrict_public_buckets,
    ])
    error_message = "The bucket can't be public."
  }
}

run "cloudfront_sends_the_secret_to_the_api" {
  command = apply

  assert {
    condition = nonsensitive([
      for header in flatten([for origin in aws_cloudfront_distribution.this.origin : tolist(origin.custom_header) if origin.origin_id == "api"]) : [header.name, header.value]
    ] == [["x-origin-secret", random_password.origin["1"].result]])
    error_message = "Every request to the API needs the header with the secret."
  }

  assert {
    condition     = output.origin_secret_hashes == [for version in ["1", "2"] : nonsensitive(sha256(random_password.origin[version].result))]
    error_message = "The API has to accept the next secret as well."
  }

  assert {
    condition     = nonsensitive(length(distinct(values(random_password.origin)[*].result)) == 2 && alltrue([for secret in random_password.origin : length(secret.result) == 64]))
    error_message = "CloudFront needs two different secrets with 64 characters."
  }
}

run "the_bucket_does_not_get_the_secret" {
  command = apply

  assert {
    condition     = nonsensitive(alltrue([for origin in aws_cloudfront_distribution.this.origin : length(origin.custom_header) == 0 if origin.origin_id == "page"]))
    error_message = "Requests to the bucket can't have the secret."
  }
}

run "the_secret_can_be_rotated" {
  command = apply

  variables {
    origin_secret_version = 2
  }

  assert {
    condition = alltrue([
      for header in flatten([for origin in aws_cloudfront_distribution.this.origin : tolist(origin.custom_header) if origin.origin_id == "api"]) :
      contains(run.the_bucket_does_not_get_the_secret.origin_secret_hashes, nonsensitive(sha256(header.value)))
    ])
    error_message = "The API has to know the new secret before CloudFront sends it."
  }

  assert {
    condition     = length(setintersection(run.the_bucket_does_not_get_the_secret.origin_secret_hashes, output.origin_secret_hashes)) == 1
    error_message = "The API can't accept the old secret anymore."
  }
}

run "the_files_of_a_preview_can_be_deleted" {
  command = apply

  assert {
    condition     = aws_s3_bucket.page.force_destroy
    error_message = "The bucket of a preview has to be deleted together with its files."
  }
}

run "the_files_of_staging_and_production_are_protected" {
  command = apply

  variables {
    name      = "evergreen-staging"
    protected = true
  }

  assert {
    condition     = !aws_s3_bucket.page.force_destroy
    error_message = "The bucket of staging and production can't be deleted together with its files."
  }
}
