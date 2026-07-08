data "archive_file" "fn" {
  for_each    = local.functions
  type        = "zip"
  source_dir  = "${path.module}/lambda_src/${each.key}"
  output_path = "${path.module}/.build/${each.key}.zip"
}

resource "aws_cloudwatch_log_group" "fn" {
  for_each          = local.functions
  name              = "/aws/lambda/${local.name}-${each.key}"
  retention_in_days = 30
  kms_key_id        = aws_kms_key.main.arn
}

resource "aws_lambda_function" "fn" {
  for_each = local.functions

  function_name    = "${local.name}-${each.key}"
  role             = aws_iam_role.fn[each.key].arn
  runtime          = "python3.12"
  handler          = "handler.main"
  filename         = data.archive_file.fn[each.key].output_path
  source_code_hash = data.archive_file.fn[each.key].output_base64sha256
  timeout          = each.value.timeout
  memory_size      = 512

  # No reserved concurrency for the POC: low-quota accounts (total ~10) can't reserve while
  # keeping AWS's required 10 unreserved. In prod, reserve here to isolate the read API.
  reserved_concurrent_executions = -1

  tracing_config { mode = "Active" }

  environment {
    variables = {
      ENVIRONMENT          = var.environment
      TABLE_PREFIX         = local.name
      RAW_BUCKET           = aws_s3_bucket.raw.bucket
      AUDIT_BUCKET         = aws_s3_bucket.audit.bucket
      WORK_QUEUE_URL       = aws_sqs_queue.work.url
      IE_MODEL_ID          = var.ie_model_id
      INFERENTIAL_MODEL_ID = var.inferential_model_id
      STATE_MACHINE_ARN    = local.state_machine_arn
    }
  }

  depends_on = [aws_cloudwatch_log_group.fn]
}
