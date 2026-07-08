"""Ingestion: validate the process exists, register a run, hand the browser presigned S3 PUT
URLs for the (unlabelled) files the banker dropped in one box, then — on submit — verify the
uploads and start the Step Functions run. Document *types* are inferred later by the pipeline,
not chosen by the banker. RBAC scope comes from the Cognito JWT claims.
"""
import json
import os
import uuid

import boto3

from idp.awsstore import DynamoStore
from idp.lambda_api import bad_request, body_json, forbidden, has_role, ok, path_param, subject

RAW_BUCKET = os.environ["RAW_BUCKET"]
STATE_MACHINE_ARN = os.environ["STATE_MACHINE_ARN"]

_store = DynamoStore()
_sfn = boto3.client("stepfunctions")


def main(event, _context):
    route = event.get("routeKey", "")
    if not has_role(event, "banker"):
        return forbidden("requires banker role")

    if route == "POST /runs":
        return _create_run(event)
    if route.endswith("/submit"):
        return _submit_run(event)
    return ok({"status": "noop"})


def _create_run(event):
    body = body_json(event)
    process_type = body.get("process_type")
    if not process_type:
        return bad_request("process_type required")
    if not _store.process_exists(process_type):
        return bad_request(f"proceso '{process_type}' no existe o no está publicado")

    # The banker drops N files into one box; we presign one slot per file. Types are
    # classified by the pipeline, so here a file is just an opaque doc-N with its own key.
    file_names = body.get("files") or []
    if not file_names:
        return bad_request("al menos un archivo es requerido")

    version = _store.active_version(process_type)
    run_id = str(uuid.uuid4())
    _store.put_run(run_id, process_type, subject(event), version, status="DRAFT")

    upload = []
    for i, name in enumerate(file_names, start=1):
        doc_id = f"doc-{i}"
        s3_key = f"{run_id}/{doc_id}.pdf"
        _store.put_document(run_id, doc_id, "desconocido", s3_key)
        upload.append({"doc_id": doc_id, "name": name,
                       "url": _store.presign_put(RAW_BUCKET, s3_key)})

    return ok({"run_id": run_id, "rule_set_version": version, "upload_urls": upload})


def _submit_run(event):
    run_id = path_param(event, "id")
    run = _store.get_run(run_id)
    if not run:
        return bad_request("unknown run")

    docs = _store.list_documents(run_id)
    missing = [d["doc_id"] for d in docs if not _store.head_object(RAW_BUCKET, d["s3_key"])]
    if missing:
        return bad_request(f"archivos no subidos: {', '.join(missing)}")
    for d in docs:
        _store.mark_document_uploaded(run_id, d["doc_id"])

    payload = {
        "run_id": run_id,
        "process_type": run["process_type"],
        "rule_set_version": run["rule_set_version"],
        "documents": [{"doc_id": d["doc_id"], "s3_key": d["s3_key"]} for d in docs],
    }
    _sfn.start_execution(stateMachineArn=STATE_MACHINE_ARN,
                         name=f"{run_id}-{uuid.uuid4().hex[:8]}",
                         input=json.dumps(payload))
    _store.set_status(run_id, "PROCESSING")
    return ok({"run_id": run_id, "status": "PROCESSING"})
