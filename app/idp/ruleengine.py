"""Rule engine: compose derived facts, evaluate rules, apply the confidence policy,
and produce a verdict. This is the heart of the platform.

Confidence policy (from the design):
  - low confidence on a NON decision-critical field   -> informational warning (audited)
  - low confidence on a decision-critical field whose uncertainty STRADDLES the rule
    threshold (could flip cumple<->no-cumple)          -> verdict fails closed, field UNVERIFIED
"""
from __future__ import annotations

import operator

from .models import DerivedFact, RuleResult, Verdict
from .primitives import PRIMITIVES

OPS = {
    ">=": operator.ge, "<=": operator.le, ">": operator.gt,
    "<": operator.lt, "==": operator.eq, "!=": operator.ne,
}


def compute_facts(config: dict, fields, ctx) -> dict[str, DerivedFact]:
    facts: dict[str, DerivedFact] = {}
    for spec in config.get("derived_facts", []):
        primitive = PRIMITIVES[spec["primitive"]]
        fact = primitive(fields, spec.get("args", {}), ctx)
        fact.name = spec["name"]
        facts[spec["name"]] = fact
    return facts


def _apply(op: str, a, b) -> bool:
    if a is None:
        return False
    try:
        return OPS[op](a, b)
    except Exception:
        return False


def _straddles(value, threshold, confidence) -> bool | None:
    """True if the value's uncertainty band crosses the threshold. None if non-numeric."""
    try:
        v, t = float(value), float(threshold)
    except (TypeError, ValueError):
        return None
    band = (1.0 - confidence) * abs(v) + 1e-9
    return (v - band) < t <= (v + band)


def _reason(rule: dict, fact: DerivedFact | None, passed: bool, unverified: bool) -> str:
    name = rule.get("name", rule["id"])
    val = fact.value if fact else "N/D"
    if unverified:
        return f"{name}: valor={val} — NO VERIFICADO (baja confianza en campo decisivo; requiere revisión del banquero)"
    return f"{name}: valor={val} — {'CUMPLE' if passed else 'NO CUMPLE'}"


def evaluate(config: dict, facts: dict[str, DerivedFact]) -> list[RuleResult]:
    version = config["version"]
    results: list[RuleResult] = []
    for rule in config["rules"]:
        expr = rule["expr"]
        fact = facts.get(expr["fact"])
        value = fact.value if fact else None
        confidence = fact.confidence if fact else 0.0
        decision_critical = bool(rule.get("decision_critical", False))
        conf_threshold = float(rule.get("confidence_threshold", 0.0))

        passed = _apply(expr["op"], value, expr["value"])
        uncertain = confidence < conf_threshold

        straddle = _straddles(value, expr["value"], confidence)
        # For non-numeric comparisons a low-confidence decision-critical field is, by
        # definition, unsafe (we can't bound it) -> treat as straddling.
        could_flip = straddle if straddle is not None else True

        unverified = decision_critical and uncertain and could_flip
        warning = uncertain and not unverified

        rr = RuleResult(
            rule_id=rule["id"],
            rule_version=version,
            passed=passed,
            reason=_reason(rule, fact, passed, unverified),
            fact=expr["fact"],
            fact_value=value,
            confidence=confidence,
            decision_critical=decision_critical,
            rule_type=rule.get("type", "deterministic"),
            unverified=unverified,
            warning=warning,
            evidence=fact.inputs if fact else [],
        )
        if rr.rule_type == "inferential" and fact and fact.inference:
            rr.model_version = fact.inference.get("model_version")
            rr.prompt = fact.inference.get("prompt")
            rr.response = fact.inference.get("response")
        results.append(rr)
    return results


def build_verdict(run_id: str, config: dict, results: list[RuleResult]) -> Verdict:
    cumple = all(r.passed for r in results) and not any(r.unverified for r in results)
    return Verdict(
        run_id=run_id,
        process_type=config["process_type"],
        rule_set_version=config["version"],
        cumple=cumple,
        results=results,
        warnings=[r.reason for r in results if r.warning],
        unverified=[r.rule_id for r in results if r.unverified],
        reasons=[r.reason for r in results],
    )
