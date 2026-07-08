"""Storage. LocalStore (JSON files) for offline runs; the DynamoDB/S3 store plugs in
behind the same interface in the Lambda handlers. Provenance is append-only."""
from __future__ import annotations

import json
import os
import time
from dataclasses import asdict


class LocalStore:
    def __init__(self, root: str = ".idp_runs"):
        self.root = root
        os.makedirs(root, exist_ok=True)

    def save_run(self, run_id: str, record: dict) -> str:
        path = os.path.join(self.root, f"{run_id}.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(record, fh, ensure_ascii=False, indent=2, default=str)
        return path

    def save_audit(self, run_id: str, record: dict) -> str:
        """Append-only provenance log (the WORM/S3-Object-Lock analogue locally)."""
        path = os.path.join(self.root, "audit.log.jsonl")
        entry = {"ts": time.time(), "run_id": run_id, **record}
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")
        return path
