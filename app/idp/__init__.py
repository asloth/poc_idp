"""IDP eligibility engine (shared by the local CLI and the Lambda handlers)."""
from .models import DerivedFact, ExtractedField, RuleResult, Verdict
from .pipeline import run_case
from .ruleengine import build_verdict, compute_facts, evaluate

__all__ = [
    "ExtractedField", "DerivedFact", "RuleResult", "Verdict",
    "run_case", "compute_facts", "evaluate", "build_verdict",
]
