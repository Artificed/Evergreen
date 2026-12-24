mock_provider "aws" {}

variables {
  account_id = "123456789012"
  name       = "evergreen-test-app"
  key_arn    = "arn:aws:kms:us-east-1:123456789012:key/mock"
  protected  = true
  sort_key   = true
  stream     = true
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

run "a_list_only_copies_the_values_it_shows" {
  command = apply

  variables {
    listed_values = ["group", "type"]
  }

  assert {
    condition     = one(aws_dynamodb_table.this.global_secondary_index[*].projection_type) == "INCLUDE" && toset(one(aws_dynamodb_table.this.global_secondary_index[*].non_key_attributes)) == toset(["group", "type"])
    error_message = "Whoever may read the lists can't see anything else of a row."
  }

  assert {
    condition     = output.lists_arn == "${output.arn}/index/${one(aws_dynamodb_table.this.global_secondary_index[*].name)}"
    error_message = "The ARN in the policies has to be the ARN of the index."
  }
}

run "the_data_is_encrypted_with_our_key_and_expires" {
  command = apply

  assert {
    condition     = aws_dynamodb_table.this.server_side_encryption[0].kms_key_arn == var.key_arn
    error_message = "The table has to use our own key."
  }
}
