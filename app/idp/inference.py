"""Eval-time inference providers for inferential rules.

Two implementations:
  - LocalInference: deterministic stand-in (runs with no AWS) — used for demos/tests.
  - BedrockInference: pinned-model Bedrock call (the production path).

Both return a provenance dict {value, confidence, model_version, prompt, response} so an
inferential verdict is as auditable as a deterministic one.
"""
from __future__ import annotations

import json
import unicodedata


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().strip()
    return " ".join(s.split())


def _apply_prompt_template(prompt_template: str, applicant_name: str, deed_owner_name: str) -> str:
    """Substitute known placeholders without str.format (templates may contain JSON braces)."""
    prompt = prompt_template
    for key, val in {
        "{applicant_name}": applicant_name,
        "{deed_owner_name}": deed_owner_name,
        "{solicitante}": applicant_name,
        "{propietario_escritura}": deed_owner_name,
    }.items():
        prompt = prompt.replace(key, val)
    return prompt


class LocalInference:
    """Deterministic, offline stand-in for the Bedrock eval-time call."""

    model_version = "local-heuristic-v1"

    def is_owner(self, applicant_name: str, deed_owner_name: str,
                 prompt_template: str | None = None) -> dict:
        import difflib

        ratio = difflib.SequenceMatcher(None, _norm(applicant_name), _norm(deed_owner_name)).ratio()
        value = ratio >= 0.85
        if prompt_template:
            prompt = _apply_prompt_template(prompt_template, applicant_name, deed_owner_name)
        else:
            prompt = (
                "¿El solicitante es el propietario registrado del inmueble?\n"
                f"solicitante='{applicant_name}' propietario_escritura='{deed_owner_name}'"
            )
        response = json.dumps({"is_owner": value, "name_similarity": round(ratio, 3)})
        return {
            "value": value,
            "confidence": round(ratio, 2),
            "model_version": self.model_version,
            "prompt": prompt,
            "response": response,
        }


class BedrockInference:
    """Production path: a single pinned-model Bedrock call (no agent loop)."""

    def __init__(self, model_id: str, region: str | None = None):
        import boto3  # imported lazily so the local path needs no AWS deps

        self.model_id = model_id
        self.client = boto3.client("bedrock-runtime", region_name=region)

    def is_owner(self, applicant_name: str, deed_owner_name: str,
                 prompt_template: str | None = None) -> dict:
        if prompt_template:
            prompt = _apply_prompt_template(prompt_template, applicant_name, deed_owner_name)
        else:
            prompt = (
                "Responde SOLO JSON {\"is_owner\": bool, \"confidence\": number}. "
                "¿El solicitante es el propietario registrado del inmueble? "
                f"solicitante='{applicant_name}' propietario_escritura='{deed_owner_name}'"
            )
        body = {
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": 256,
            "messages": [{"role": "user", "content": prompt}],
        }
        resp = self.client.invoke_model(modelId=self.model_id, body=json.dumps(body))
        raw = resp["body"].read().decode()
        parsed = json.loads(json.loads(raw)["content"][0]["text"])
        return {
            "value": bool(parsed["is_owner"]),
            "confidence": float(parsed.get("confidence", 0.5)),
            "model_version": self.model_id,
            "prompt": prompt,
            "response": raw,
        }
