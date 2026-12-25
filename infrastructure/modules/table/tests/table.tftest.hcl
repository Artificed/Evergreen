mock_provider "aws" {}

variables {
  account_id    = "123456789012"
  name          = "evergreen-test-app"
  key_arn       = "arn:aws:kms:us-east-1:123456789012:key/mock"
  protected     = true
  sort_key      = true
  stream        = true
  listed_values = ["group", "type"]
}

run "the_index_and_its_arn_match" {
  command = apply

  assert {
    condition     = output.lists_arn == "${output.arn}/index/${one(aws_dynamodb_table.this.global_secondary_index[*].name)}"
    error_message = "The output has to be the ARN of the index."
  }
}
