mock_provider "aws" {}

variables {
  account_id = "123456789012"
  name       = "evergreen-test-app"
  key_arn    = "arn:aws:kms:us-east-1:123456789012:key/mock"
  protected  = true
}

run "the_table_is_protected_and_can_be_restored" {
  command = apply

  assert {
    condition     = aws_dynamodb_table.this.deletion_protection_enabled && aws_dynamodb_table.this.point_in_time_recovery[0].enabled
    error_message = "A protected table needs deletion protection and point in time recovery."
  }
}

run "a_preview_table_can_be_removed" {
  command = apply

  variables {
    protected = false
  }

  assert {
    condition     = !aws_dynamodb_table.this.deletion_protection_enabled
    error_message = "A preview has to be able to remove its table."
  }
}

run "every_change_goes_to_the_stream" {
  command = apply

  assert {
    condition     = aws_dynamodb_table.this.stream_enabled && aws_dynamodb_table.this.stream_view_type == "NEW_IMAGE"
    error_message = "The publisher needs each row as it was saved."
  }
}

run "the_data_is_encrypted_with_our_key_and_expires" {
  command = apply

  assert {
    condition     = aws_dynamodb_table.this.server_side_encryption[0].kms_key_arn == var.key_arn
    error_message = "The table has to use our own key."
  }

  assert {
    condition     = one(aws_dynamodb_table.this.ttl[*].attribute_name) == "expires_at"
    error_message = "The code writes the expiry date in expires_at."
  }
}
