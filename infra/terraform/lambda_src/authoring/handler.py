"""Rule authoring (business-manager / admin only). A full rule-set config is saved as a new
draft version in process_config; publishing flips the ACTIVE pointer. Because ingestion/submit
always read the active version, a published change applies to the next run in real time.
"""
from idp.awsstore import DynamoStore
from idp.lambda_api import bad_request, body_json, forbidden, has_role, not_found, ok, path_param

_store = DynamoStore()

REQUIRED_KEYS = ("process_type", "required_documents", "document_schemas", "derived_facts", "rules")


def main(event, _context):
    route = event.get("routeKey", "")
    if not has_role(event, "business-manager"):
        return forbidden("requires business-manager role")

    if route == "POST /rules":
        return _save_draft(event)
    if route.endswith("/publish"):
        return _publish(event)
    return ok({"status": "noop"})


def _save_draft(event):
    config = body_json(event)
    missing = [k for k in REQUIRED_KEYS if k not in config]
    if missing:
        return bad_request(f"missing config keys: {', '.join(missing)}")

    process_type = config["process_type"]
    existing = _store.list_config_versions(process_type)
    next_n = max((int(v.lstrip("v")) for v in existing if v.lstrip("v").isdigit()), default=0) + 1
    config["version"] = f"v{next_n}"
    _store.put_config(config)
    return ok({"process_type": process_type, "version": config["version"], "status": "DRAFT"})


def _publish(event):
    body = body_json(event)
    process_type = body.get("process_type") or path_param(event, "id")
    version = body.get("version")
    if not (process_type and version):
        return bad_request("process_type and version required")
    try:
        _store.load_config(process_type, version)  # ensure it exists
    except KeyError:
        return not_found("no such config version")
    _store.set_active_version(process_type, version)
    return ok({"process_type": process_type, "active_version": version, "status": "PUBLISHED"})
