provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project     = "poc-idp"
      Environment = var.environment
      ManagedBy   = "terraform"
    }
  }
}
