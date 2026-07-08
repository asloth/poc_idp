# POC — IDP Eligibility Platform (Banking)

Intelligent Document Processing for banking product eligibility. A banker uploads a client's
documents for a product (mortgage, auto loan, PLD, credit card, insurance), the platform
extracts the key fields, evaluates the product's business rules, and returns a single,
fully-provenanced verdict: **¿el cliente cumple las reglas o no?**

## Repository layout
| Path | Contents |
|---|---|
| `client-reqs.txt` | Original brief, annotated with the post-grilling decisions (superseded items kept for the trail) |
| `docs/01-system-design.md` | System Design Doc — C4 + sequence diagrams, decisions/trade-offs, data model, reliability/cost, security, observability |
| `docs/02-ai-ie-evaluation-plan.md` | Extraction, derivation, validation, quality metrics & golden set |
| `docs/03-mlops-operations.md` | Versioning, drift detection, backpressure, cost controls, teardown |
| `app/` | **Runnable** rule engine (stdlib-only): extract→derive→validate→verdict, CLI + tests |
| `infra/terraform/` | AWS infrastructure as code (`apply`/`destroy`-clean); `validation` Lambda calls `app/idp` |

## Run the engine now (no AWS, no installs)
```bash
cd app
python -m unittest discover -s tests -v            # 7 tests
python -m idp.cli --config sample_data/process_hipotecario.json \
                  --case   sample_data/case_straddle.json --today 2026-06-23
```
`case_good`→CUMPLE, `case_bad`→NO CUMPLE, `case_straddle`→NO CUMPLE + UNVERIFIED (fail-closed).

## Design in one breath
Single bank; serverless; async one-shot runs with **P95 < 2 min**. Per-doc **Textract OCR +
Bedrock IE**, a **two-layer rule engine** (engineering primitives × business-manager
composition), eval-time **direct Bedrock** calls for inferential rules (pinned + provenanced),
and **minimal human-in-the-loop** — the banker verifies only the ~1–2% of low-confidence
fields that could flip the verdict, and those corrections feed a **golden set**. Everything is
**versioned, retained, and auditable**.

## Diagrams
The C4 (context/container) and sequence diagrams are Mermaid in `docs/01-system-design.md` —
render in any Mermaid-aware viewer (GitHub, VS Code Mermaid preview).
