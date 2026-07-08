"""Rule engine Lambda — the production entrypoint that calls the shared `idp` package.

Invoked by Step Functions after extraction + derivation. It loads the derived facts written
by the derivation step, runs the SAME rule engine used locally (evaluate -> verdict with the
confidence/straddle policy), persists per-rule results + the verdict to DynamoDB (append-only),
and writes an immutable provenance bundle to the WORM audit bucket.

The `idp` package is vendored into this function by `infra/terraform/build.sh` before zipping.
"""
from idp.awsstore import DynamoStore
from idp.ruleengine import build_verdict, evaluate

_store = DynamoStore()


def main(event, _context):
    run_id = event["run_id"]
    process_type = event["process_type"]
    version = event["rule_set_version"]
    attempt = int(event.get("attempt", 1))

    config = _store.load_config(process_type, version)
    facts = _store.load_derived_facts(run_id)

    results = evaluate(config, facts)
    verdict = build_verdict(run_id, config, results)

    # Manifest check: the required document set comes from the business-manager's rules.
    # If a required type wasn't uploaded/classified, the case can't comply (fail-closed).
    required = set(config.get("required_documents", []))
    present = {d.get("doc_type") for d in _store.list_documents(run_id)}
    missing = sorted(required - present)
    vdict = verdict.to_dict()
    if missing:
        vdict["cumple"] = False
        vdict["reasons"] = [f"Falta documento requerido: {m}" for m in missing] + vdict["reasons"]

    # Append-only per-rule results + verdict on the run row.
    _store.put_rule_results(run_id, results, attempt=attempt)
    _store.update_verdict(run_id, vdict, status="DONE")
    _store.put_run_attr(run_id, "missing_documents", missing)

    _store.put_audit(process_type, run_id, attempt, {
        "verdict": vdict,
        "missing_documents": missing,
        "derived_facts": {k: f.__dict__ for k, f in facts.items()},
    })

    return {
        "run_id": run_id,
        "verdict": "CUMPLE" if vdict["cumple"] else "NO CUMPLE",
        "unverified": verdict.unverified,
        "missing_documents": missing,
    }
