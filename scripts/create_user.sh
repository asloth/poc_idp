#!/usr/bin/env bash
# Create a Cognito user in a role group with a permanent password (no force-change).
# Usage: scripts/create_user.sh <username> <email> <banker|business-manager|auditor|admin> [password]
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
TF="$HERE/../infra/terraform"

USERNAME="${1:?username required}"
EMAIL="${2:?email required}"
GROUP="${3:?group required}"
PASS="${4:-Idp-Demo-2026!}"

POOL="$(terraform -chdir="$TF" output -raw cognito_user_pool_id)"

aws cognito-idp admin-create-user --user-pool-id "$POOL" --username "$USERNAME" \
  --user-attributes Name=email,Value="$EMAIL" Name=email_verified,Value=true \
  --message-action SUPPRESS >/dev/null
aws cognito-idp admin-set-user-password --user-pool-id "$POOL" --username "$USERNAME" \
  --password "$PASS" --permanent
aws cognito-idp admin-add-user-to-group --user-pool-id "$POOL" --username "$USERNAME" \
  --group-name "$GROUP"

echo "Created '$USERNAME' in group '$GROUP'. Password: $PASS"
