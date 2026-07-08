"""Core data model for the IDP pipeline. Plain dataclasses (stdlib only)."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Optional


@dataclass
class ExtractedField:
    doc_id: str
    doc_type: str
    field: str
    value: Any
    confidence: float
    source_region: Optional[str] = None
    attempt: int = 1


@dataclass
class DerivedFact:
    name: str
    value: Any
    confidence: float
    method: str
    inputs: list[str] = field(default_factory=list)
    # Provenance for inferential facts: {model_version, prompt, response, confidence}
    inference: Optional[dict] = None


@dataclass
class RuleResult:
    rule_id: str
    rule_version: str
    passed: bool
    reason: str
    fact: str
    fact_value: Any
    confidence: float
    decision_critical: bool
    rule_type: str = "deterministic"
    unverified: bool = False
    warning: bool = False
    evidence: list[str] = field(default_factory=list)
    # Inferential provenance (None for deterministic/probabilistic rules)
    model_version: Optional[str] = None
    prompt: Optional[str] = None
    response: Optional[str] = None


@dataclass
class Verdict:
    run_id: str
    process_type: str
    rule_set_version: str
    cumple: bool
    results: list[RuleResult] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    unverified: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    attempt: int = 1

    def to_dict(self) -> dict:
        return asdict(self)
