resource "aws_cloudwatch_log_group" "sfn" {
  name              = "/aws/states/${local.name}-run"
  retention_in_days = 30
  kms_key_id        = aws_kms_key.main.arn
}

# Run orchestration: parallel per-doc extraction (Map) -> derive -> validate -> verdict.
# Retries on Bedrock/Textract throttling are encoded as Retry blocks (absorbs ~20% failures).
resource "aws_sfn_state_machine" "run" {
  name     = "${local.name}-run"
  role_arn = aws_iam_role.sfn.arn
  type     = "STANDARD" # full execution history for audit/provenance

  logging_configuration {
    log_destination        = "${aws_cloudwatch_log_group.sfn.arn}:*"
    include_execution_data = true
    level                  = "ALL"
  }

  tracing_configuration { enabled = true }

  definition = jsonencode({
    Comment = "IDP run: extract -> derive -> validate"
    StartAt = "ExtractAll"
    States = {
      ExtractAll = {
        Type           = "Map"
        ItemsPath      = "$.documents"
        MaxConcurrency = 10
        # Inject run-level context into each per-document iteration so the extraction
        # Lambda knows the run_id + which rule-set version's document schema to use.
        ItemSelector = {
          "run_id.$"           = "$.run_id"
          "process_type.$"     = "$.process_type"
          "rule_set_version.$" = "$.rule_set_version"
          "doc.$"              = "$$.Map.Item.Value"
        }
        Iterator = {
          StartAt = "Extract"
          States = {
            Extract = {
              Type     = "Task"
              Resource = aws_lambda_function.fn["extraction"].arn
              Retry = [{
                ErrorEquals     = ["ThrottlingException", "ModelTimeoutException", "ServiceUnavailableException", "States.TaskFailed"]
                IntervalSeconds = 2
                MaxAttempts     = 5
                BackoffRate     = 2.0
                JitterStrategy  = "FULL"
              }]
              End = true
            }
          }
        }
        ResultPath = "$.extraction"
        Next       = "Derive"
      }
      Derive = {
        Type     = "Task"
        Resource = aws_lambda_function.fn["derivation"].arn
        Retry = [{
          ErrorEquals     = ["ThrottlingException", "States.TaskFailed"]
          IntervalSeconds = 2
          MaxAttempts     = 5
          BackoffRate     = 2.0
        }]
        ResultPath = "$.derived"
        Next       = "Validate"
      }
      Validate = {
        Type     = "Task"
        Resource = aws_lambda_function.fn["validation"].arn
        Retry = [{
          ErrorEquals     = ["ThrottlingException", "ModelTimeoutException", "States.TaskFailed"]
          IntervalSeconds = 2
          MaxAttempts     = 5
          BackoffRate     = 2.0
          JitterStrategy  = "FULL"
        }]
        End = true
      }
    }
  })
}
