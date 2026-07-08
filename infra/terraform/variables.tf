variable "region" {
  description = "AWS region"
  type        = string
  default     = "us-east-1"
}

variable "environment" {
  description = "Deployment environment (dev/prod). Drives naming and protection."
  type        = string
  default     = "dev"
}

variable "project" {
  description = "Project/name prefix"
  type        = string
  default     = "poc-idp"
}

variable "ie_model_id" {
  description = "Pinned Bedrock model/inference-profile ID for information extraction (Haiku-class)."
  type        = string
  # Cross-region inference profile confirmed accessible in this account.
  default = "us.anthropic.claude-haiku-4-5-20251001-v1:0"
}

variable "inferential_model_id" {
  description = "Pinned Bedrock model/inference-profile ID for inferential rules. POC uses Haiku for both (Haiku access is confirmed); bump to a Sonnet profile once enabled."
  type        = string
  default     = "us.anthropic.claude-haiku-4-5-20251001-v1:0"
}

variable "enable_audit_object_lock" {
  description = "WORM (S3 Object Lock) on the audit bucket. FALSE for POC (clean destroy); TRUE for prod."
  type        = bool
  default     = false
}

variable "audit_object_lock_days" {
  description = "WORM retention (days) for the immutable audit store (only when enable_audit_object_lock=true)."
  type        = number
  default     = 3650
}

variable "force_destroy_buckets" {
  description = "POC convenience: allow `terraform destroy` to empty/remove buckets. Set false in prod."
  type        = bool
  default     = true
}

variable "alarm_email" {
  description = "Optional email for ops alarms (SNS subscription). Empty = no subscription."
  type        = string
  default     = ""
}
