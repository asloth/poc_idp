"""Derivation layer: compute derived facts from the extracted fields (aggregations,
classifiers, cross-document entity resolution). Engineering owns these primitives; the
business manager only composes them in rules. Each derived fact stores {value, method,
confidence, inputs, inference?} for provenance.

Inferential primitives (e.g. is_registered_owner) call Bedrock via BedrockInference.
"""
import os
from datetime import date

from idp.awsstore import DynamoStore
from idp.inference import BedrockInference
from idp.ruleengine import compute_facts

INFERENTIAL_MODEL_ID = os.environ["INFERENTIAL_MODEL_ID"]

_store = DynamoStore()
_inference = BedrockInference(INFERENTIAL_MODEL_ID)


def main(event, _context):
    run_id = event["run_id"]
    config = _store.load_config(event["process_type"], event["rule_set_version"])

    fields = _store.load_extracted_fields(run_id)
    ctx = {"today": date.today(), "inference": _inference}
    facts = compute_facts(config, fields, ctx)
    _store.put_derived_facts(run_id, facts)

    return {"run_id": run_id, "facts_derived": len(facts)}
