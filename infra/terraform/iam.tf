data "aws_iam_policy_document" "lambda_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

# One role per function (least privilege).
resource "aws_iam_role" "fn" {
  for_each           = local.functions
  name               = "${local.name}-fn-${each.key}"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

# Baseline: logs + KMS (every function reads/writes encrypted data or logs).
data "aws_iam_policy_document" "baseline" {
  statement {
    actions   = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["arn:aws:logs:${var.region}:${local.account}:*"]
  }
  statement {
    actions   = ["kms:Decrypt", "kms:GenerateDataKey", "kms:Encrypt"]
    resources = [aws_kms_key.main.arn]
  }
  statement {
    actions   = ["xray:PutTraceSegments", "xray:PutTelemetryRecords"]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "baseline" {
  for_each = local.functions
  name     = "baseline"
  role     = aws_iam_role.fn[each.key].id
  policy   = data.aws_iam_policy_document.baseline.json
}

locals {
  all_table_arns = [for t in aws_dynamodb_table.this : t.arn]
  rw_actions     = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:Query", "dynamodb:BatchWriteItem", "dynamodb:BatchGetItem"]
  ro_actions     = ["dynamodb:GetItem", "dynamodb:Query", "dynamodb:BatchGetItem"]
}

# ---- ingestion: S3 presign + runs/documents + start state machine ----
data "aws_iam_policy_document" "ingestion" {
  statement {
    actions   = ["s3:PutObject", "s3:GetObject"]
    resources = ["${aws_s3_bucket.raw.arn}/*"]
  }
  statement {
    actions   = local.rw_actions
    resources = [aws_dynamodb_table.this["runs"].arn, aws_dynamodb_table.this["documents"].arn, aws_dynamodb_table.this["process_config"].arn]
  }
  statement {
    actions   = ["states:StartExecution"]
    resources = [local.state_machine_arn]
  }
}

# ---- extraction: Textract + Bedrock + raw read + fields write + sqs ----
data "aws_iam_policy_document" "extraction" {
  statement {
    actions   = ["textract:AnalyzeDocument", "textract:DetectDocumentText", "textract:StartDocumentAnalysis", "textract:GetDocumentAnalysis"]
    resources = ["*"]
  }
  statement {
    # POC-scoped: cross-region inference profiles route to foundation models in several
    # regions, so a single pinned ARN is insufficient. Tighten to the specific
    # inference-profile + per-region foundation-model ARNs for prod.
    actions   = ["bedrock:InvokeModel"]
    resources = ["*"]
  }
  statement {
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.raw.arn}/*"]
  }
  statement {
    actions   = local.rw_actions
    resources = [aws_dynamodb_table.this["documents"].arn, aws_dynamodb_table.this["extracted_fields"].arn]
  }
  statement {
    # load_config() reads the active process config to get document_schemas.
    actions   = local.ro_actions
    resources = [aws_dynamodb_table.this["process_config"].arn]
  }
  statement {
    actions   = ["sqs:SendMessage", "sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"]
    resources = [aws_sqs_queue.work.arn, aws_sqs_queue.dlq.arn]
  }
}

# ---- derivation: Bedrock classifiers + read fields + write derived ----
data "aws_iam_policy_document" "derivation" {
  statement {
    actions   = ["bedrock:InvokeModel"] # POC-scoped (inference profiles span regions)
    resources = ["*"]
  }
  statement {
    # load_config() reads the active process config to get rules/derived_facts definitions.
    actions   = local.ro_actions
    resources = [aws_dynamodb_table.this["extracted_fields"].arn, aws_dynamodb_table.this["process_config"].arn]
  }
  statement {
    actions   = local.rw_actions
    resources = [aws_dynamodb_table.this["derived_facts"].arn]
  }
}

# ---- validation: Bedrock inferential + rules/facts read + results write + WORM audit ----
data "aws_iam_policy_document" "validation" {
  statement {
    actions   = ["bedrock:InvokeModel"] # POC-scoped (inference profiles span regions)
    resources = ["*"]
  }
  statement {
    # list_documents() queries documents for the manifest check (required_documents vs present).
    actions   = local.ro_actions
    resources = [aws_dynamodb_table.this["rules"].arn, aws_dynamodb_table.this["derived_facts"].arn, aws_dynamodb_table.this["extracted_fields"].arn, aws_dynamodb_table.this["process_config"].arn, aws_dynamodb_table.this["documents"].arn]
  }
  statement {
    # NOTE: no dynamodb:DeleteItem on rule_results (append-only audit).
    # BatchWriteItem is required by boto3 batch_writer() used in put_rule_results.
    actions   = ["dynamodb:PutItem", "dynamodb:BatchWriteItem", "dynamodb:UpdateItem", "dynamodb:Query"]
    resources = [aws_dynamodb_table.this["rule_results"].arn, aws_dynamodb_table.this["runs"].arn, aws_dynamodb_table.this["golden_set"].arn]
  }
  statement {
    actions   = ["s3:PutObject"] # WORM bucket: write-once, no delete/overwrite granted
    resources = ["${aws_s3_bucket.audit.arn}/*"]
  }
}

# ---- read_api: read-only across operational tables (+ scan process_config for the catalog) ----
data "aws_iam_policy_document" "read_api" {
  statement {
    actions   = local.ro_actions
    resources = local.all_table_arns
  }
  statement {
    actions   = ["dynamodb:Scan"]
    resources = [aws_dynamodb_table.this["process_config"].arn]
  }
}

# ---- authoring: Bedrock agent + rules/process_config write ----
data "aws_iam_policy_document" "authoring" {
  statement {
    actions   = ["bedrock:InvokeModel"] # POC-scoped (inference profiles span regions)
    resources = ["*"]
  }
  statement {
    actions   = local.rw_actions
    resources = [aws_dynamodb_table.this["rules"].arn, aws_dynamodb_table.this["process_config"].arn]
  }
}

# POC convenience: full DynamoDB access on all tables for every Lambda.
# The per-function policies still restrict Textract/Bedrock/S3/SQS/SFN per function.
# Tighten table-level permissions per function before going to production.
data "aws_iam_policy_document" "dynamodb_full" {
  statement {
    actions = [
      "dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem",
      "dynamodb:Query", "dynamodb:Scan", "dynamodb:BatchWriteItem", "dynamodb:BatchGetItem",
    ]
    resources = local.all_table_arns
  }
}

resource "aws_iam_role_policy" "dynamodb_full" {
  for_each = local.functions
  name     = "dynamodb-full"
  role     = aws_iam_role.fn[each.key].id
  policy   = data.aws_iam_policy_document.dynamodb_full.json
}

resource "aws_iam_role_policy" "fn_specific" {
  for_each = local.functions
  name     = "fn-specific"
  role     = aws_iam_role.fn[each.key].id
  policy = lookup({
    ingestion  = data.aws_iam_policy_document.ingestion.json
    extraction = data.aws_iam_policy_document.extraction.json
    derivation = data.aws_iam_policy_document.derivation.json
    validation = data.aws_iam_policy_document.validation.json
    read_api   = data.aws_iam_policy_document.read_api.json
    authoring  = data.aws_iam_policy_document.authoring.json
  }, each.key)
}

# ---- Step Functions execution role ----
data "aws_iam_policy_document" "sfn_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["states.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "sfn" {
  name               = "${local.name}-sfn"
  assume_role_policy = data.aws_iam_policy_document.sfn_assume.json
}

data "aws_iam_policy_document" "sfn" {
  statement {
    actions = ["lambda:InvokeFunction"]
    resources = [
      aws_lambda_function.fn["extraction"].arn,
      aws_lambda_function.fn["derivation"].arn,
      aws_lambda_function.fn["validation"].arn,
    ]
  }
  statement {
    actions   = ["logs:CreateLogDelivery", "logs:GetLogDelivery", "logs:UpdateLogDelivery", "logs:DeleteLogDelivery", "logs:ListLogDeliveries", "logs:PutResourcePolicy", "logs:DescribeResourcePolicies", "logs:DescribeLogGroups"]
    resources = ["*"]
  }
  statement {
    actions   = ["xray:PutTraceSegments", "xray:PutTelemetryRecords", "xray:GetSamplingRules", "xray:GetSamplingTargets"]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "sfn" {
  name   = "sfn"
  role   = aws_iam_role.sfn.id
  policy = data.aws_iam_policy_document.sfn.json
}
