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

run "every_change_goes_to_the_stream" {
  command = apply

  assert {
    condition     = aws_dynamodb_table.this.stream_enabled && aws_dynamodb_table.this.stream_view_type == "NEW_IMAGE"
    error_message = "The publisher needs each row as it was saved."
  }
}

run "a_table_can_do_without_a_sort_key_and_a_stream" {
  command = apply

  variables {
    sort_key = false
    stream   = false
  }

  assert {
    condition     = toset(aws_dynamodb_table.this.attribute[*].name) == toset(["pk"]) && aws_dynamodb_table.this.range_key == null
    error_message = "Powertools finds an answer by one key."
  }

  assert {
    condition     = !aws_dynamodb_table.this.stream_enabled
    error_message = "Nobody reads these changes."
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

run "a_table_without_lists_has_no_index" {
  command = apply

  assert {
    condition     = length(aws_dynamodb_table.this.global_secondary_index) == 0 && toset(aws_dynamodb_table.this.attribute[*].name) == toset(["pk", "sk"])
    error_message = "Nobody reads this index, but every row in it has a price."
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
