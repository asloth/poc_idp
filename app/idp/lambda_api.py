"""Shared helpers for the API Gateway (HTTP API, payload v2) Lambda handlers:
JSON responses, request-body parsing, and RBAC derived from the Cognito JWT claims that
API Gateway has already validated. Scope/role comes from the token, never a client header.
"""
from __future__ import annotations

import json
from typing import Any

_CORS = {
    "content-type": "application/json",
    "access-control-allow-origin": "*",
}


def respond(status: int, body: Any) -> dict:
    return {"statusCode": status, "headers": _CORS,
            "body": json.dumps(body, ensure_ascii=False, default=str)}


def ok(body: Any) -> dict:
    return respond(200, body)


def bad_request(msg: str) -> dict:
    return respond(400, {"error": msg})


def forbidden(msg: str = "forbidden") -> dict:
    return respond(403, {"error": msg})


def not_found(msg: str = "not found") -> dict:
    return respond(404, {"error": msg})


def body_json(event: dict) -> dict:
    raw = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        import base64
        raw = base64.b64decode(raw).decode()
    try:
        return json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        return {}


def path_param(event: dict, name: str) -> str | None:
    return (event.get("pathParameters") or {}).get(name)


def claims(event: dict) -> dict:
    try:
        return event["requestContext"]["authorizer"]["jwt"]["claims"]
    except (KeyError, TypeError):
        return {}


def groups(event: dict) -> list[str]:
    """Cognito puts group membership in the `cognito:groups` claim (string or list)."""
    g = claims(event).get("cognito:groups", [])
    if isinstance(g, str):
        # Cognito serializes the claim as e.g. "[banker admin]" in HTTP API v2.
        g = g.strip("[]").replace(",", " ").split()
    return list(g)


def subject(event: dict) -> str:
    return claims(event).get("sub", "unknown")


def has_role(event: dict, *allowed: str) -> bool:
    gs = set(groups(event))
    return "admin" in gs or bool(gs.intersection(allowed))
