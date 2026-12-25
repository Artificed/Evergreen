mock_provider "aws" {
  mock_data "aws_iam_policy_document" {
    defaults = {
      json = "{}"
    }
  }

  mock_resource "aws_cloudfront_function" {
    defaults = {
      arn = "arn:aws:cloudfront::123456789012:function/mock"
    }
  }
}

variables {
  account_id = "123456789012"
  name       = "evergreen-pr-12"
  artifacts  = "../evergreen/tests/fixtures"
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

run "cloudfront_sends_the_secret_to_the_api" {
  command = apply

  assert {
    condition = nonsensitive([
      for header in flatten([for origin in aws_cloudfront_distribution.this.origin : tolist(origin.custom_header) if origin.origin_id == "api"]) : [header.name, header.value]
    ] == [["x-origin-secret", random_password.origin["1"].result]])
    error_message = "Every request to the API needs the header with the secret."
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
      contains(run.cloudfront_sends_the_secret_to_the_api.origin_secret_hashes, nonsensitive(sha256(header.value)))
    ])
    error_message = "The API has to know the new secret before CloudFront sends it."
  }

  assert {
    condition     = length(setintersection(run.cloudfront_sends_the_secret_to_the_api.origin_secret_hashes, output.origin_secret_hashes)) == 1
    error_message = "The API can't accept the old secret anymore."
  }
}
