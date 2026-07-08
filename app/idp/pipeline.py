"""Pipeline orchestrator — the local equivalent of the Step Functions run:
extract -> derive -> validate -> verdict, with full provenance.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import date

from .extraction import StubExtractor
from .inference import LocalInference
from .ruleengine import build_verdict, compute_facts, evaluate


def run_case(case: dict, config: dict, *, store=None, today: date | None = None,
             extractor=None, inference=None) -> tuple:
    """Run one case end-to-end. Returns (verdict, provenance_record)."""
    extractor = extractor or StubExtractor()
    inference = inference or LocalInference()
    today = today or date.today()
    ctx = {"today": today, "inference": inference}

    # 1) extract  2) derive  3) validate  4) verdict
    fields = extractor.extract(case["documents"])
    facts = compute_facts(config, fields, ctx)
    results = evaluate(config, facts)
    verdict = build_verdict(case["run_id"], config, results)

    record = {
        "run_id": case["run_id"],
        "process_type": config["process_type"],
        "rule_set_version": config["version"],
        "attempt": int(case.get("attempt", 1)),
        "extracted_fields": [asdict(f) for f in fields],
        "derived_facts": {k: asdict(v) for k, v in facts.items()},
        "verdict": verdict.to_dict(),
    }
    if store is not None:
        store.save_run(case["run_id"], record)
        store.save_audit(case["run_id"], record)
    return verdict, record
