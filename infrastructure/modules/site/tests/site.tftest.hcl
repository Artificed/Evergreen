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

run "names_carry_the_environment" {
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
    error_message = "Every name has to match the pattern that the deploy role is allowed to manage."
  }
}

run "answers_of_the_api_are_never_kept" {
  command = apply

  assert {
    condition     = aws_cloudfront_distribution.this.ordered_cache_behavior[0].cache_policy_id == "4135ea2d-6df8-44a3-9df3-4b5a84be39ad"
    error_message = "A visitor could see the account of somebody else."
  }
}

run "nobody_uses_the_site_without_encryption" {
  command = apply

  assert {
    condition = [
      aws_cloudfront_distribution.this.default_cache_behavior[0].viewer_protocol_policy,
      aws_cloudfront_distribution.this.ordered_cache_behavior[0].viewer_protocol_policy,
    ] == ["redirect-to-https", "https-only"]
    error_message = "An access token can't be sent over plain HTTP first."
  }

  assert {
    condition = flatten([
      for origin in aws_cloudfront_distribution.this.origin : [
        for settings in origin.custom_origin_config : [settings.origin_protocol_policy, settings.origin_ssl_protocols]
      ]
    ]) == ["https-only", "TLSv1.2"]
    error_message = "CloudFront has to talk to the API in the same way."
  }
}

run "only_this_site_can_read_the_files" {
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
    error_message = "Another distribution can't get the files."
  }

  assert {
    condition = alltrue([
      aws_s3_bucket_public_access_block.page.block_public_acls,
      aws_s3_bucket_public_access_block.page.block_public_policy,
      aws_s3_bucket_public_access_block.page.ignore_public_acls,
      aws_s3_bucket_public_access_block.page.restrict_public_buckets,
    ])
    error_message = "The bucket itself is never public."
  }
}

run "the_site_proves_to_the_api_who_it_is" {
  command = apply

  assert {
    condition = nonsensitive([
      for header in flatten([for origin in aws_cloudfront_distribution.this.origin : tolist(origin.custom_header) if origin.origin_id == "api"]) : [header.name, header.value]
    ] == [["x-origin-secret", random_password.origin["1"].result]])
    error_message = "The API only answers when the request has the secret."
  }

  assert {
    condition     = output.origin_secret_hashes == [for version in ["1", "2"] : nonsensitive(sha256(random_password.origin[version].result))]
    error_message = "The API has to accept the next secret as well."
  }

  assert {
    condition     = nonsensitive(length(distinct(values(random_password.origin)[*].result)) == 2 && alltrue([for secret in random_password.origin : length(secret.result) == 64]))
    error_message = "Nobody can guess two different secrets with 64 characters."
  }
}

run "the_page_never_gets_the_secret" {
  command = apply

  assert {
    condition     = nonsensitive(alltrue([for origin in aws_cloudfront_distribution.this.origin : length(origin.custom_header) == 0 if origin.origin_id == "page"]))
    error_message = "Only the API needs it."
  }
}

run "a_new_version_replaces_the_secret_without_a_break" {
  command = apply

  variables {
    origin_secret_version = 2
  }

  assert {
    condition = alltrue([
      for header in flatten([for origin in aws_cloudfront_distribution.this.origin : tolist(origin.custom_header) if origin.origin_id == "api"]) :
      contains(run.the_page_never_gets_the_secret.origin_secret_hashes, nonsensitive(sha256(header.value)))
    ])
    error_message = "The API has to know the new secret before CloudFront sends it."
  }

  assert {
    condition     = length(setintersection(run.the_page_never_gets_the_secret.origin_secret_hashes, output.origin_secret_hashes)) == 1
    error_message = "The old secret can't work anymore."
  }
}

run "only_a_preview_loses_its_files" {
  command = apply

  assert {
    condition     = aws_s3_bucket.page.force_destroy
    error_message = "A preview has to disappear completely."
  }
}

run "a_real_site_keeps_its_files" {
  command = apply

  variables {
    name      = "evergreen-staging"
    protected = true
  }

  assert {
    condition     = !aws_s3_bucket.page.force_destroy
    error_message = "The files of staging and production can't be deleted together with the bucket."
  }
}
