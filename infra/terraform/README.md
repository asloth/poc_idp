# IDP Platform — Terraform

Stands up the full serverless IDP stack in one AWS account (single bank). Designed so you
can **create and destroy on demand** (`apply` / `destroy`) for POC / cost control.

## What it creates
- **KMS** CMK (S3 + DynamoDB + logs encryption)
- **S3**: `raw` (versioned, KMS), `audit` (Object Lock WORM), `artifacts`
- **DynamoDB**: 8 tables (PITR + KMS); `rule_results` is append-only (no Delete grant)
- **Cognito** user pool + groups (`banker`, `business-manager`, `auditor`, `admin`)
- **Lambda** x6 (ingestion, extraction, derivation, validation, read_api, authoring) — least-privilege role each
- **Step Functions** STANDARD state machine: `ExtractAll (Map) -> Derive -> Validate`, with Bedrock/Textract retry/backoff
- **SQS** work queue + DLQ
- **API Gateway** HTTP API + Cognito JWT authorizer
- **CloudWatch** dashboard, alarms (run P95, DLQ, failures), **AWS Budgets** cost guardrail, SNS topic

## Prerequisites
- Terraform >= 1.6, AWS credentials with admin-ish perms in a sandbox account
- **Bedrock model access enabled** in the region for the pinned model ids
- Pin real model ids in `terraform.tfvars` (the defaults are placeholders)

## Usage
```bash
cd infra/terraform
./build.sh                                      # vendor the shared idp/ package into each Lambda
cp terraform.tfvars.example terraform.tfvars    # edit model ids / region
terraform init
terraform plan
terraform apply
# ... tear it all down when done:
terraform destroy
```

## Notes / prod-hardening TODO
- `force_destroy_buckets = true` and Object Lock retention are POC-friendly; in prod the
  WORM audit bucket is intentionally hard to delete (compliance) — flip `force_destroy_buckets=false`.
- `validation/handler.py` is **fully wired** to the shared `idp` rule engine (DynamoDB + WORM
  audit + pinned-model Bedrock inference). `extraction` still needs the real Textract+Bedrock IE
  body filled in (`idp.extraction.BedrockExtractor`); `ingestion`/`read_api`/`authoring` are thin
  adapters with documented IO. The engine itself (`app/idp`) is real, runs offline, and is tested.
- Tighten CORS `allow_origins` to the SPA origin.
- Configure an S3 remote backend (`versions.tf`) for shared/stateful use.
- Frontend SPA hosting (S3+CloudFront) not included — add when the UI exists.
