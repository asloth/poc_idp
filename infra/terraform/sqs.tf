# Buffer + DLQ for AI calls (absorbs ~20% Bedrock/Textract throttling).
resource "aws_sqs_queue" "dlq" {
  name                      = "${local.name}-extract-dlq"
  kms_master_key_id         = aws_kms_key.main.id
  message_retention_seconds = 1209600 # 14 days
}

resource "aws_sqs_queue" "work" {
  name                       = "${local.name}-extract-work"
  kms_master_key_id          = aws_kms_key.main.id
  visibility_timeout_seconds = 120
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = 5
  })
}
