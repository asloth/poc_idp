output "api_endpoint" {
  description = "Base URL of the HTTP API"
  value       = aws_apigatewayv2_api.http.api_endpoint
}

output "cognito_user_pool_id" {
  value = aws_cognito_user_pool.main.id
}

output "cognito_client_id" {
  value = aws_cognito_user_pool_client.spa.id
}

output "raw_bucket" {
  value = aws_s3_bucket.raw.bucket
}

output "audit_bucket" {
  value = aws_s3_bucket.audit.bucket
}

output "state_machine_arn" {
  value = aws_sfn_state_machine.run.arn
}

output "dynamodb_tables" {
  value = { for k, t in aws_dynamodb_table.this : k => t.name }
}

output "dashboard" {
  value = "https://${var.region}.console.aws.amazon.com/cloudwatch/home?region=${var.region}#dashboards:name=${aws_cloudwatch_dashboard.main.dashboard_name}"
}

output "site_url" {
  description = "CloudFront URL of the SPA"
  value       = "https://${aws_cloudfront_distribution.site.domain_name}"
}

output "site_bucket" {
  value = aws_s3_bucket.site.bucket
}

output "cloudfront_distribution_id" {
  value = aws_cloudfront_distribution.site.id
}
