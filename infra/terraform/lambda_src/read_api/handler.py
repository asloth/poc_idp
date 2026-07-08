"""Read API: process catalog, verdict + per-rule breakdown, and provenance. Indexed
DynamoDB reads only, no LLM on this path (target < 400ms). Any authenticated role may read.
"""
import json
import os

from idp.awsstore import DynamoStore
from idp.lambda_api import not_found, ok, path_param

AUDIT_BUCKET = os.environ["AUDIT_BUCKET"]

_store = DynamoStore()


def main(event, _context):
    route = event.get("routeKey", "")

    if route == "GET /processes":
        return ok({"processes": _store.list_active_processes()})

    if route == "GET /processes/{id}/config":
        pt = path_param(event, "id")
        try:
            version = _store.active_version(pt)
            config = _store.load_config(pt, version)
        except KeyError:
            return not_found(f"no active config for process '{pt}'")
        return ok({"process_type": pt, "config": config})

    run_id = path_param(event, "id")
    run = _store.get_run(run_id) if run_id else None
    if not run:
        return not_found("unknown run")

    if route.endswith("/provenance"):
        return _provenance(run, run_id)
    return _summary(run, run_id)


def _summary(run, run_id):
    verdict = json.loads(run["verdict"]) if run.get("verdict") else None
    missing = json.loads(run["missing_documents"]) if run.get("missing_documents") else []
    return ok({
        "run_id": run_id,
        "status": run.get("status"),
        "process_type": run.get("process_type"),
        "rule_set_version": run.get("rule_set_version"),
        "verdict": ("CUMPLE" if verdict["cumple"] else "NO CUMPLE") if verdict else None,
        "rules": verdict["results"] if verdict else [],
        "warnings": verdict["warnings"] if verdict else [],
        "unverified": verdict["unverified"] if verdict else [],
        "reasons": verdict["reasons"] if verdict else [],
        "missing_documents": missing,
        "documents": [
            {"doc_id": d["doc_id"], "doc_type": d.get("doc_type"),
             "classify_confidence": d.get("classify_confidence")}
            for d in _store.list_documents(run_id)
        ],
    })


def _provenance(run, run_id):
    results = _store.load_rule_results(run_id)
    fields = _store.load_extracted_fields(run_id)
    facts = _store.load_derived_facts(run_id)
    attempt = 1
    return ok({
        "run_id": run_id,
        "attempts": sorted({r.rule_version for r in results}),
        "rule_results": [r.__dict__ for r in results],
        "extracted_fields": [
            {"doc_id": f.doc_id, "doc_type": f.doc_type, "field": f.field,
             "value": f.value, "confidence": f.confidence, "source_region": f.source_region}
            for f in fields
        ],
        "derived_facts": {k: f.__dict__ for k, f in facts.items()},
        "audit_object": f"s3://{AUDIT_BUCKET}/{run['process_type']}/{run_id}/attempt-{attempt}.json",
    })
