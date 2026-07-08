# Ops-alerts topic. Not KMS-encrypted (carries no PII) so CloudWatch/Budgets can publish
# without extra KMS grants — one less POC failure mode.
resource "aws_sns_topic" "alarms" {
  name = "${local.name}-alarms"
}

# Allow CloudWatch alarms and AWS Budgets to publish to the topic.
data "aws_iam_policy_document" "alarms_topic" {
  statement {
    sid       = "AllowServicesPublish"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.alarms.arn]
    principals {
      type        = "Service"
      identifiers = ["cloudwatch.amazonaws.com", "budgets.amazonaws.com"]
    }
  }
}

resource "aws_sns_topic_policy" "alarms" {
  arn    = aws_sns_topic.alarms.arn
  policy = data.aws_iam_policy_document.alarms_topic.json
}

resource "aws_sns_topic_subscription" "email" {
  count     = var.alarm_email == "" ? 0 : 1
  topic_arn = aws_sns_topic.alarms.arn
  protocol  = "email"
  endpoint  = var.alarm_email
}

# DLQ depth > 0 => persistent AI failures / poison docs.
resource "aws_cloudwatch_metric_alarm" "dlq" {
  alarm_name          = "${local.name}-extract-dlq-not-empty"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 1
  metric_name         = "ApproximateNumberOfMessagesVisible"
  namespace           = "AWS/SQS"
  period              = 300
  statistic           = "Maximum"
  threshold           = 0
  dimensions          = { QueueName = aws_sqs_queue.dlq.name }
  alarm_actions       = [aws_sns_topic.alarms.arn]
}

# Run processing duration P95 approaching the 2-min SLO.
resource "aws_cloudwatch_metric_alarm" "run_p95" {
  alarm_name          = "${local.name}-run-duration-p95"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 3
  metric_name         = "ExecutionTime"
  namespace           = "AWS/States"
  extended_statistic  = "p95"
  period              = 300
  threshold           = 110000 # ms (110s, under the 2-min SLO)
  dimensions          = { StateMachineArn = aws_sfn_state_machine.run.arn }
  alarm_actions       = [aws_sns_topic.alarms.arn]
}

# Step Functions execution failures.
resource "aws_cloudwatch_metric_alarm" "sfn_failed" {
  alarm_name          = "${local.name}-run-failures"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 1
  metric_name         = "ExecutionsFailed"
  namespace           = "AWS/States"
  period              = 300
  statistic           = "Sum"
  threshold           = 0
  dimensions          = { StateMachineArn = aws_sfn_state_machine.run.arn }
  alarm_actions       = [aws_sns_topic.alarms.arn]
}

# Monthly cost guardrail.
resource "aws_budgets_budget" "monthly" {
  name         = "${local.name}-monthly"
  budget_type  = "COST"
  limit_amount = "1500"
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  notification {
    comparison_operator       = "GREATER_THAN"
    threshold                 = 80
    threshold_type            = "PERCENTAGE"
    notification_type         = "ACTUAL"
    subscriber_sns_topic_arns = [aws_sns_topic.alarms.arn]
  }
}

# Operational + quality dashboard.
# Custom metrics (warning-rate, UNVERIFIED-rate, golden-set accuracy) are emitted by the
# validation Lambda via EMF under namespace "IDP".
resource "aws_cloudwatch_dashboard" "main" {
  dashboard_name = "${local.name}-overview"
  dashboard_body = jsonencode({
    widgets = [

      # ── Row 1: Step Functions health ─────────────────────────────────────
      {
        type = "metric", x = 0, y = 0, width = 8, height = 6,
        properties = {
          title  = "Pipeline — runs por estado"
          region = var.region
          view   = "timeSeries"
          metrics = [
            ["AWS/States", "ExecutionsSucceeded", "StateMachineArn", aws_sfn_state_machine.run.arn, { stat = "Sum", label = "Exitosos", color = "#2ca02c" }],
            ["AWS/States", "ExecutionsFailed",    "StateMachineArn", aws_sfn_state_machine.run.arn, { stat = "Sum", label = "Fallidos",  color = "#d62728" }],
            ["AWS/States", "ExecutionsTimedOut",  "StateMachineArn", aws_sfn_state_machine.run.arn, { stat = "Sum", label = "Timeout",   color = "#ff7f0e" }],
          ]
          period = 300
        }
      },
      {
        type = "metric", x = 8, y = 0, width = 8, height = 6,
        properties = {
          title       = "Pipeline — duración P95 vs SLO 2 min"
          region      = var.region
          metrics     = [["AWS/States", "ExecutionTime", "StateMachineArn", aws_sfn_state_machine.run.arn, { stat = "p95", label = "P95 duración (ms)" }]]
          annotations = { horizontal = [{ label = "SLO 120s", value = 120000, color = "#d62728" }] }
          period      = 300
        }
      },
      {
        type = "metric", x = 16, y = 0, width = 8, height = 6,
        properties = {
          title  = "Cola de reintentos (DLQ) — mensajes visibles"
          region = var.region
          metrics = [["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", aws_sqs_queue.dlq.name, { stat = "Maximum", label = "DLQ depth", color = "#d62728" }]]
          period = 60
          annotations = { horizontal = [{ label = "Alerta", value = 1, color = "#d62728" }] }
        }
      },

      # ── Row 2: Lambda errors + invocations ───────────────────────────────
      {
        type = "metric", x = 0, y = 6, width = 12, height = 6,
        properties = {
          title  = "Lambda — errores por función"
          region = var.region
          view   = "timeSeries"
          metrics = [
            ["AWS/Lambda", "Errors", "FunctionName", "${local.name}-ingestion",  { stat = "Sum", label = "ingestion"  }],
            ["AWS/Lambda", "Errors", "FunctionName", "${local.name}-extraction", { stat = "Sum", label = "extraction" }],
            ["AWS/Lambda", "Errors", "FunctionName", "${local.name}-derivation", { stat = "Sum", label = "derivation" }],
            ["AWS/Lambda", "Errors", "FunctionName", "${local.name}-validation", { stat = "Sum", label = "validation" }],
            ["AWS/Lambda", "Errors", "FunctionName", "${local.name}-read_api",   { stat = "Sum", label = "read_api"   }],
            ["AWS/Lambda", "Errors", "FunctionName", "${local.name}-authoring",  { stat = "Sum", label = "authoring"  }],
          ]
          period = 300
        }
      },
      {
        type = "metric", x = 12, y = 6, width = 12, height = 6,
        properties = {
          title  = "Lambda — invocaciones por función"
          region = var.region
          view   = "timeSeries"
          metrics = [
            ["AWS/Lambda", "Invocations", "FunctionName", "${local.name}-ingestion",  { stat = "Sum", label = "ingestion"  }],
            ["AWS/Lambda", "Invocations", "FunctionName", "${local.name}-extraction", { stat = "Sum", label = "extraction" }],
            ["AWS/Lambda", "Invocations", "FunctionName", "${local.name}-derivation", { stat = "Sum", label = "derivation" }],
            ["AWS/Lambda", "Invocations", "FunctionName", "${local.name}-validation", { stat = "Sum", label = "validation" }],
            ["AWS/Lambda", "Invocations", "FunctionName", "${local.name}-read_api",   { stat = "Sum", label = "read_api"   }],
            ["AWS/Lambda", "Invocations", "FunctionName", "${local.name}-authoring",  { stat = "Sum", label = "authoring"  }],
          ]
          period = 300
        }
      },

      # ── Row 3: API Gateway + Lambda duration ─────────────────────────────
      {
        type = "metric", x = 0, y = 12, width = 12, height = 6,
        properties = {
          title  = "API Gateway — errores 4xx y 5xx"
          region = var.region
          metrics = [
            ["AWS/ApiGateway", "4XXError", "ApiId", aws_apigatewayv2_api.http.id, { stat = "Sum", label = "4xx (cliente)",  color = "#ff7f0e" }],
            ["AWS/ApiGateway", "5XXError", "ApiId", aws_apigatewayv2_api.http.id, { stat = "Sum", label = "5xx (servidor)", color = "#d62728" }],
          ]
          period = 300
        }
      },
      {
        type = "metric", x = 12, y = 12, width = 12, height = 6,
        properties = {
          title  = "Lambda — duración P95 (funciones lentas)"
          region = var.region
          metrics = [
            ["AWS/Lambda", "Duration", "FunctionName", "${local.name}-extraction", { stat = "p95", label = "extraction P95" }],
            ["AWS/Lambda", "Duration", "FunctionName", "${local.name}-derivation", { stat = "p95", label = "derivation P95" }],
            ["AWS/Lambda", "Duration", "FunctionName", "${local.name}-validation", { stat = "p95", label = "validation P95" }],
          ]
          period = 300
        }
      },

      # ── Row 4: quality signals (custom EMF metrics, populated after runs) ─
      {
        type = "metric", x = 0, y = 18, width = 24, height = 6,
        properties = {
          title  = "Calidad — tasa de advertencias / UNVERIFIED / golden-set accuracy"
          region = var.region
          metrics = [
            ["IDP", "WarningRate",       { stat = "Average", label = "Warning rate"        }],
            ["IDP", "UnverifiedRate",    { stat = "Average", label = "UNVERIFIED rate"      }],
            ["IDP", "GoldenSetAccuracy", { stat = "Average", label = "Golden-set accuracy"  }],
          ]
          period = 300
        }
      },

    ]
  })
}
