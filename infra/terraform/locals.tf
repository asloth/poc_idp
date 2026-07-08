data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  name    = "${var.project}-${var.environment}"
  account = data.aws_caller_identity.current.account_id

  # Constructed (not a resource ref) to break the lambda <-> state-machine dependency cycle.
  state_machine_arn = "arn:aws:states:${var.region}:${data.aws_caller_identity.current.account_id}:stateMachine:${var.project}-${var.environment}-run"

  # DynamoDB tables: name => { hash_key, range_key(optional), immutable(audit) }
  tables = {
    process_config   = { hash = "process_type", range = "version" }
    rules            = { hash = "process_type", range = "sk" } # version#rule_id
    runs             = { hash = "run_id", range = null }
    documents        = { hash = "run_id", range = "doc_id" }
    extracted_fields = { hash = "run_id", range = "sk" } # doc_id#field#attempt
    derived_facts    = { hash = "run_id", range = "fact_name" }
    rule_results     = { hash = "run_id", range = "sk", immutable = true } # rule_id#attempt
    golden_set       = { hash = "pk", range = "entry_id" }                 # pk = doc_type#field
  }

  # Lambda functions: name => { handler dir, timeout, extra perms }
  functions = {
    ingestion  = { timeout = 15 }
    extraction = { timeout = 90 }
    derivation = { timeout = 60 }
    validation = { timeout = 90 }
    read_api   = { timeout = 10 }
    authoring  = { timeout = 120 }
  }
}
