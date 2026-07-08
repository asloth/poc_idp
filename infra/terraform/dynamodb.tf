resource "aws_dynamodb_table" "this" {
  for_each = local.tables

  name         = "${local.name}-${each.key}"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = each.value.hash
  range_key    = try(each.value.range, null)

  attribute {
    name = each.value.hash
    type = "S"
  }

  dynamic "attribute" {
    for_each = try(each.value.range, null) == null ? [] : [each.value.range]
    content {
      name = attribute.value
      type = "S"
    }
  }

  point_in_time_recovery { enabled = true }

  server_side_encryption {
    enabled     = true
    kms_key_arn = aws_kms_key.main.arn
  }

  # Stream provenance-bearing tables for downstream WORM mirroring / audit.
  stream_enabled   = try(each.value.immutable, false)
  stream_view_type = try(each.value.immutable, false) ? "NEW_IMAGE" : null
}
