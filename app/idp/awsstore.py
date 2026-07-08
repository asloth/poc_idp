"""AWS storage adapter for the Lambda handlers.

`LocalStore` (store.py) backs offline CLI runs with JSON files; `DynamoStore` is the
production equivalent used by the Step Functions Lambdas. Both keep provenance append-only.

To avoid the DynamoDB resource's rejection of native `float`, every payload that carries
numbers (extracted fields, derived facts, rule results, verdicts) is stored as a JSON string
under a single attribute and rehydrated on read. Key attributes stay native strings so they
remain queryable. boto3 is imported lazily so importing this module never requires AWS.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict
from typing import Any, Optional

from .models import DerivedFact, ExtractedField, RuleResult

ACTIVE = "ACTIVE"  # sentinel range key in process_config that points at the live version


def _dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)


class DynamoStore:
    """Thin DynamoDB/S3 store keyed by the `<project>-<env>` table prefix."""

    def __init__(self, table_prefix: Optional[str] = None, audit_bucket: Optional[str] = None,
                 region: Optional[str] = None):
        import boto3
        from botocore.client import Config

        self.prefix = table_prefix or os.environ["TABLE_PREFIX"]
        self.audit_bucket = audit_bucket or os.environ.get("AUDIT_BUCKET")
        self._ddb = boto3.resource("dynamodb", region_name=region)
        # SigV4 is required for presigned PUTs to the KMS-encrypted raw bucket; boto3's
        # us-east-1 default would otherwise sign presigned URLs with SigV2 and S3 rejects them.
        self._s3 = boto3.client("s3", region_name=region, config=Config(signature_version="s3v4"))

    def _t(self, name: str):
        return self._ddb.Table(f"{self.prefix}-{name}")

    # ---- process_config / rule-set versions ----
    def active_version(self, process_type: str) -> str:
        item = self._t("process_config").get_item(
            Key={"process_type": process_type, "version": ACTIVE}
        ).get("Item")
        return item["active_version"] if item else "v1"

    def load_config(self, process_type: str, version: str) -> dict:
        item = self._t("process_config").get_item(
            Key={"process_type": process_type, "version": version}
        )["Item"]
        cfg = item["config"]
        return json.loads(cfg) if isinstance(cfg, str) else cfg

    def list_config_versions(self, process_type: str) -> list[str]:
        resp = self._t("process_config").query(
            KeyConditionExpression="process_type = :p",
            ExpressionAttributeValues={":p": process_type},
            ProjectionExpression="version",
        )
        return sorted(i["version"] for i in resp.get("Items", []) if i["version"] != ACTIVE)

    def put_config(self, config: dict) -> str:
        """Store a full rule-set config at (process_type, version). Returns the version."""
        self._t("process_config").put_item(Item={
            "process_type": config["process_type"],
            "version": config["version"],
            "config": _dumps(config),
        })
        return config["version"]

    def set_active_version(self, process_type: str, version: str) -> None:
        self._t("process_config").put_item(Item={
            "process_type": process_type, "version": ACTIVE, "active_version": version,
        })

    # ---- runs ----
    def put_run(self, run_id: str, process_type: str, banker_id: str,
                rule_set_version: str, status: str = "DRAFT") -> None:
        self._t("runs").put_item(Item={
            "run_id": run_id, "process_type": process_type, "banker_id": banker_id,
            "rule_set_version": rule_set_version, "status": status,
        })

    def get_run(self, run_id: str) -> Optional[dict]:
        return self._t("runs").get_item(Key={"run_id": run_id}).get("Item")

    def set_status(self, run_id: str, status: str) -> None:
        self._t("runs").update_item(
            Key={"run_id": run_id},
            UpdateExpression="SET #s = :st",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":st": status},
        )

    def update_verdict(self, run_id: str, verdict_dict: dict, status: str = "DONE") -> None:
        self._t("runs").update_item(
            Key={"run_id": run_id},
            UpdateExpression="SET verdict = :v, #s = :st",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":v": _dumps(verdict_dict), ":st": status},
        )

    # ---- documents ----
    def put_document(self, run_id: str, doc_id: str, doc_type: str, s3_key: str,
                     status: str = "PENDING") -> None:
        self._t("documents").put_item(Item={
            "run_id": run_id, "doc_id": doc_id, "doc_type": doc_type,
            "s3_key": s3_key, "status": status,
        })

    def list_documents(self, run_id: str) -> list[dict]:
        resp = self._t("documents").query(
            KeyConditionExpression="run_id = :r",
            ExpressionAttributeValues={":r": run_id},
        )
        return resp.get("Items", [])

    def mark_document_uploaded(self, run_id: str, doc_id: str) -> None:
        self._t("documents").update_item(
            Key={"run_id": run_id, "doc_id": doc_id},
            UpdateExpression="SET #s = :st",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":st": "UPLOADED"},
        )

    def set_document_type(self, run_id: str, doc_id: str, doc_type: str,
                          confidence: float) -> None:
        """Set the classified document type (filled in by the extraction step)."""
        self._t("documents").update_item(
            Key={"run_id": run_id, "doc_id": doc_id},
            UpdateExpression="SET doc_type = :dt, classify_confidence = :c",
            ExpressionAttributeValues={":dt": doc_type, ":c": str(confidence)},
        )

    # ---- process catalog ----
    def list_active_processes(self) -> list[dict]:
        """Every process that has an ACTIVE version, with its required-documents manifest.
        Used to populate the banker's process dropdown and validate existence."""
        resp = self._t("process_config").scan(
            FilterExpression="version = :a",
            ExpressionAttributeValues={":a": ACTIVE},
        )
        out = []
        for ptr in resp.get("Items", []):
            pt = ptr["process_type"]
            try:
                cfg = self.load_config(pt, ptr["active_version"])
            except KeyError:
                continue
            out.append({
                "process_type": pt,
                "label": cfg.get("label", pt),
                "active_version": ptr["active_version"],
                "required_documents": cfg.get("required_documents", []),
                "document_types": list(cfg.get("document_schemas", {}).keys()),
            })
        return sorted(out, key=lambda p: p["process_type"])

    def process_exists(self, process_type: str) -> bool:
        return self._t("process_config").get_item(
            Key={"process_type": process_type, "version": ACTIVE}
        ).get("Item") is not None

    def put_run_attr(self, run_id: str, name: str, value) -> None:
        self._t("runs").update_item(
            Key={"run_id": run_id},
            UpdateExpression="SET #n = :v",
            ExpressionAttributeNames={"#n": name},
            ExpressionAttributeValues={":v": _dumps(value) if not isinstance(value, str) else value},
        )

    # ---- extracted_fields (append-only, versioned by attempt) ----
    def put_extracted_fields(self, run_id: str, fields: list[ExtractedField]) -> int:
        tbl = self._t("extracted_fields")
        with tbl.batch_writer() as bw:
            for f in fields:
                bw.put_item(Item={
                    "run_id": run_id,
                    "sk": f"{f.doc_id}#{f.field}#{f.attempt}",
                    "doc_id": f.doc_id, "doc_type": f.doc_type, "field": f.field,
                    "payload": _dumps(asdict(f)),
                })
        return len(fields)

    def load_extracted_fields(self, run_id: str, attempt: Optional[int] = None
                              ) -> list[ExtractedField]:
        resp = self._t("extracted_fields").query(
            KeyConditionExpression="run_id = :r",
            ExpressionAttributeValues={":r": run_id},
        )
        out: list[ExtractedField] = []
        for item in resp.get("Items", []):
            data = json.loads(item["payload"])
            if attempt is not None and int(data.get("attempt", 1)) != attempt:
                continue
            out.append(ExtractedField(**data))
        return out

    # ---- derived_facts ----
    def put_derived_facts(self, run_id: str, facts: dict[str, DerivedFact]) -> int:
        tbl = self._t("derived_facts")
        with tbl.batch_writer() as bw:
            for name, fact in facts.items():
                bw.put_item(Item={
                    "run_id": run_id, "fact_name": name, "payload": _dumps(asdict(fact)),
                })
        return len(facts)

    def load_derived_facts(self, run_id: str) -> dict[str, DerivedFact]:
        resp = self._t("derived_facts").query(
            KeyConditionExpression="run_id = :r",
            ExpressionAttributeValues={":r": run_id},
        )
        out: dict[str, DerivedFact] = {}
        for item in resp.get("Items", []):
            data = json.loads(item["payload"])
            out[item["fact_name"]] = DerivedFact(**data)
        return out

    # ---- rule_results (append-only audit) ----
    def put_rule_results(self, run_id: str, results: list[RuleResult], attempt: int = 1) -> int:
        tbl = self._t("rule_results")
        with tbl.batch_writer() as bw:
            for r in results:
                bw.put_item(Item={
                    "run_id": run_id, "sk": f"{r.rule_id}#{attempt}",
                    "payload": _dumps(asdict(r)),
                })
        return len(results)

    def load_rule_results(self, run_id: str) -> list[RuleResult]:
        resp = self._t("rule_results").query(
            KeyConditionExpression="run_id = :r",
            ExpressionAttributeValues={":r": run_id},
        )
        return [RuleResult(**json.loads(i["payload"])) for i in resp.get("Items", [])]

    # ---- WORM audit bundle ----
    def put_audit(self, process_type: str, run_id: str, attempt: int, bundle: dict) -> str:
        key = f"{process_type}/{run_id}/attempt-{attempt}.json"
        self._s3.put_object(
            Bucket=self.audit_bucket, Key=key,
            Body=_dumps(bundle).encode(), ContentType="application/json",
        )
        return key

    # ---- presigned upload for the browser ----
    def presign_put(self, raw_bucket: str, key: str, expires: int = 900) -> str:
        return self._s3.generate_presigned_url(
            "put_object",
            Params={"Bucket": raw_bucket, "Key": key, "ContentType": "application/pdf"},
            ExpiresIn=expires,
        )

    def head_object(self, bucket: str, key: str) -> bool:
        try:
            self._s3.head_object(Bucket=bucket, Key=key)
            return True
        except Exception:
            return False
