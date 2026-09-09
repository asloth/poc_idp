"""Capabilities/derivation layer — the primitives engineering ships.

Business managers COMPOSE these into rules; they never author the primitives themselves.
Each primitive turns extracted fields into a DerivedFact {value, confidence, method, inputs}.
"""
from __future__ import annotations

import statistics
from datetime import date

from .models import DerivedFact, ExtractedField


def _get(fields: list[ExtractedField], doc_type: str, name: str) -> ExtractedField | None:
    for f in fields:
        if f.doc_type == doc_type and f.field == name:
            return f
    return None


def _collect(fields: list[ExtractedField], doc_type: str, name: str) -> list[ExtractedField]:
    return [f for f in fields if f.doc_type == doc_type and f.field == name]


def age_from(fields, args, ctx) -> DerivedFact:
    f = _get(fields, args["doc_type"], args["field"])
    if not f or f.value is None:
        return DerivedFact("age", None, 0.0, "age_from", [])
    bd = date.fromisoformat(str(f.value))
    today: date = ctx["today"]
    age = today.year - bd.year - ((today.month, today.day) < (bd.month, bd.day))
    return DerivedFact("age", age, f.confidence, "age_from", [f"{f.doc_type}.{f.field}"])


def avg_income_last_n_months(fields, args, ctx) -> DerivedFact:
    items = _collect(fields, "recibo_nomina", "ingreso_neto")
    if not items:
        return DerivedFact("avg_income", None, 0.0, "avg_income_last_n_months", [])
    n = int(args.get("n", 3))
    chosen = items[-n:]
    avg = round(statistics.fmean(float(f.value) for f in chosen), 2)
    conf = round(min(f.confidence for f in chosen), 2)  # weakest link
    return DerivedFact(
        "avg_income", avg, conf, "avg_income_last_n_months",
        [f"{f.doc_type}.{f.field}#{f.doc_id}" for f in chosen],
    )


def classify_income_stability(fields, args, ctx) -> DerivedFact:
    items = _collect(fields, "recibo_nomina", "ingreso_neto")
    vals = [float(f.value) for f in items]
    if len(vals) < 2:
        return DerivedFact("income_stability", "desconocido", 0.0, "classify_income_stability", [])
    mean = statistics.fmean(vals)
    cv = (statistics.pstdev(vals) / mean) if mean else 1.0
    value = "fija" if cv < 0.10 else "variable"
    # Confidence grows with distance from the 0.10 decision boundary: clearly stable or
    # clearly variable income -> high confidence; near the boundary -> low confidence.
    conf = round(min(0.99, 0.5 + abs(cv - 0.10) * 4), 2)
    return DerivedFact(
        "income_stability", value, conf, "classify_income_stability",
        ["recibo_nomina.ingreso_neto"],
    )


def is_registered_owner(fields, args, ctx) -> DerivedFact:
    applicant = _get(fields, "identificacion", "nombre")
    owner = _get(fields, "escritura_propiedad", "propietario")
    if not applicant or not owner:
        return DerivedFact("is_owner", False, 0.0, "is_registered_owner", [])
    args = args or {}
    prompt_template = args.get("prompt_template")
    res = ctx["inference"].is_owner(
        str(applicant.value),
        str(owner.value),
        prompt_template=prompt_template,
    )
    return DerivedFact(
        "is_owner", res["value"], res["confidence"], "is_registered_owner",
        ["identificacion.nombre", "escritura_propiedad.propietario"], inference=res,
    )


# Registry the rule engine resolves `derived_facts[].primitive` against.
PRIMITIVES = {
    "age_from": age_from,
    "avg_income_last_n_months": avg_income_last_n_months,
    "classify_income_stability": classify_income_stability,
    "is_registered_owner": is_registered_owner,
}
