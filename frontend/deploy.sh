#!/usr/bin/env bash
# Build the SPA with config pulled from Terraform outputs, push to the site bucket,
# and invalidate CloudFront. Run after `terraform apply`.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
TF="$HERE/../infra/terraform"

out() { terraform -chdir="$TF" output -raw "$1"; }

API_ENDPOINT="$(out api_endpoint)"
USER_POOL_ID="$(out cognito_user_pool_id)"
CLIENT_ID="$(out cognito_client_id)"
REGION="$(terraform -chdir="$TF" output -json dynamodb_tables >/dev/null 2>&1; echo us-east-1)"
SITE_BUCKET="$(out site_bucket)"
DIST_ID="$(out cloudfront_distribution_id)"

cat > "$HERE/.env" <<EOF
VITE_API_ENDPOINT=$API_ENDPOINT
VITE_COGNITO_USER_POOL_ID=$USER_POOL_ID
VITE_COGNITO_CLIENT_ID=$CLIENT_ID
VITE_AWS_REGION=$REGION
EOF
echo "Wrote $HERE/.env"

npm --prefix "$HERE" run build
aws s3 sync "$HERE/dist" "s3://$SITE_BUCKET" --delete
aws cloudfront create-invalidation --distribution-id "$DIST_ID" --paths "/*" >/dev/null

echo "Deployed. Site: https://$(aws cloudfront get-distribution --id "$DIST_ID" --query 'Distribution.DomainName' --output text)"
