terraform {
  required_version = ">= 1.6.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.40"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.4"
    }
  }

  # For a real deployment, configure a remote backend (S3 + DynamoDB lock).
  # Left local for the POC so `apply`/`destroy` is fully self-contained.
  # backend "s3" {}
}
