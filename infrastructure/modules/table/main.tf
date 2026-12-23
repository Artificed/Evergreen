resource "aws_dynamodb_table" "this" {
  #checkov:skip=CKV_AWS_28:Only a preview turns it off, and its data can be thrown away
  name                        = var.name
  billing_mode                = "PAY_PER_REQUEST"
  hash_key                    = "pk"
  range_key                   = var.sort_key ? "sk" : null
  deletion_protection_enabled = var.protected
  stream_enabled              = var.stream
  stream_view_type            = var.stream ? "NEW_IMAGE" : null

  dynamic "attribute" {
    for_each = var.sort_key ? ["pk", "sk"] : ["pk"]

    content {
      name = attribute.value
      type = "S"
    }
  }

  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }

  point_in_time_recovery {
    enabled = var.protected
  }

  server_side_encryption {
    enabled     = true
    kms_key_arn = var.key_arn
  }
}
