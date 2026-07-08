# AI / Information-Extraction & Evaluation Plan

Scope: how documents become **structured fields**, how fields + rules become a **verdict**,
and how we **measure quality and trust** the result. Conversational layer is out of scope.

---

## 1. Extraction (OCR + IE)

**Pipeline per document:**
1. **OCR — Amazon Textract.** Text + key/value + tables, with per-block confidence.
2. **IE — Bedrock (Claude, fast/Haiku-class), pinned model + version.** Prompt = OCR text +
   the **expected field schema for the `doc_type`** (e.g. payslip → `{employer, net_income, period}`).
   Output is **structured JSON** (constrained / tool-style) with a per-field `confidence`.
3. **Normalization.** Dates, currency, names → canonical types; map to the run's field schema.

**Confidence** is the combination of Textract block confidence and the IE model's self-reported
field confidence (calibrated against the golden set, §4). Stored per field, per attempt, with
`source_region` so a human can jump to the pixels.

**Design choices**
- Field schema is **per `doc_type`**, decoupled from rules — the same extracted field can feed
  many rules across processes.
- Born-digital PDFs assumed (banker uploads). No phone-photo image pipeline (WhatsApp is manual,
  out of scope).
- Retries on Bedrock/Textract throttling within the 2-min budget; DLQ on persistent failure.

---

## 2. Derivation (the "capabilities" layer)

Real rules operate on **derived facts**, not raw fields. Engineering ships a versioned library
of primitives; the business manager composes them (never authors them).

| Primitive (example) | Type | Implementation |
|---|---|---|
| `avg_income_last_n_months(docs, n)` | deterministic | aggregation over extracted payslip fields |
| `classify_income_stability(series)` | probabilistic / ML | classifier → `{fija, variable}` + confidence |
| `is_registered_owner(deed, applicant)` | inferential | entity resolution + Bedrock judgment + confidence |
| `age_from(id_doc)` | deterministic | date math |

Each derived fact records `{value, method, confidence, inputs[]}` for provenance.

---

## 3. Validation (rule evaluation → verdict)

Three rule species, one unified result envelope, one verdict:

| Species | Example | Eval | Reproducibility |
|---|---|---|---|
| **Deterministic** | `age >= 18` | pure function | exact, forever |
| **Probabilistic** | `fraud_score < 0.3`, `income_stability == fija` | model/threshold | reproducible w/ pinned model + inputs |
| **Inferential (LLM)** | "¿contiene cláusula abusiva?", "¿es propietario?" | **direct Bedrock call, pinned model, structured output** | reproducible via stored `model@ver + prompt + response + confidence` |

**Verdict policy (always emits a result):**
- Evaluate all rules in the active `rule_set@version`. Combine into `CUMPLE / NO CUMPLE` with a
  **per-rule breakdown + human-readable reason + evidence**.
- **Low-confidence handling:**
  - Field **not** decision-critical → informational warning (logged for audit, no review).
  - Field **is** decision-critical **and** its uncertainty band **straddles the rule threshold**
    (could flip the verdict) → verdict **fails closed** (`NO CUMPLE`), field flagged
    **`UNVERIFIED` (rojo, shown first)**. Banker verifies/corrects in-session; correction →
    **verified golden-set entry**; re-run produces the final verdict.

This keeps the human-in-the-loop to the ~1–2% of cases that actually change the outcome.

---

## 4. Quality metrics & evaluation

**Golden set** = the evaluation backbone, built from two sources to avoid selection bias:
1. **Banker corrections** of `UNVERIFIED` decision-flipping fields → labeled hard examples.
2. **Random sample (~1%) of high-confidence, auto-decided runs**, labeled by an auditor →
   the only way to catch **confident-but-wrong silent errors** (the most dangerous failure
   in a bank). *Confirmed in scope.*

| Layer | Metric | Target (initial, calibrate) |
|---|---|---|
| Extraction | per-field precision/recall, char-error-rate | field-dependent; KYC fields ≥ 0.99 |
| Confidence | **calibration** (is "0.9" really 90%?) — reliability curve / ECE | low ECE; recalibrate thresholds from golden set |
| Inferential rules | agreement vs. human label (per rule) | per-rule SLA; gate publish below threshold |
| End-to-end | **verdict agreement** with banker's final decision | track over time; primary north-star |
| Operations | warning-rate, `UNVERIFIED`-rate per field/rule | monitored for drift |

**Threshold ownership:** confidence thresholds are **per-rule / per-field, configurable by the
business manager** in the authoring platform (a KYC field demands 0.99; a soft signal tolerates
0.80) — calibrated against the golden set, not guessed.

**Evaluation cadence:** golden-set regression run (a) nightly on accumulated labels, and
(b) **as a gate before promoting any new pinned Bedrock model version** (§MLOps).
