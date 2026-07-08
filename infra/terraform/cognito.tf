resource "aws_cognito_user_pool" "main" {
  name = "${local.name}-users"

  password_policy {
    minimum_length    = 12
    require_lowercase = true
    require_uppercase = true
    require_numbers   = true
    require_symbols   = true
  }

  mfa_configuration = "OPTIONAL"
  software_token_mfa_configuration { enabled = true }

  admin_create_user_config { allow_admin_create_user_only = true }
}

resource "aws_cognito_user_pool_client" "spa" {
  name                                 = "${local.name}-spa"
  user_pool_id                         = aws_cognito_user_pool.main.id
  generate_secret                      = false
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes                 = ["openid", "email", "profile"]
  supported_identity_providers         = ["COGNITO"]
  callback_urls                        = ["http://localhost:3000/callback"]
  explicit_auth_flows                  = ["ALLOW_USER_SRP_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"]
}

# RBAC roles as Cognito groups. Scope/role is read from the JWT by the API authorizer.
resource "aws_cognito_user_group" "groups" {
  for_each     = toset(["banker", "business-manager", "auditor", "admin"])
  name         = each.value
  user_pool_id = aws_cognito_user_pool.main.id
  description  = "RBAC role: ${each.value}"
}
