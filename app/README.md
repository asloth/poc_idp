# IDP engine (`app/`)

The real, runnable implementation of the eligibility pipeline: **extract → derive → validate →
verdict**, with the two-layer rule model and the confidence/straddle policy. Stdlib-only — runs
with no installs and no AWS. The same `idp` package is what the Lambda handlers call in production.

## Run it now

```bash
cd app
python -m idp.cli --config sample_data/process_hipotecario.json --case sample_data/case_good.json     --today 2026-06-23
python -m idp.cli --config sample_data/process_hipotecario.json --case sample_data/case_bad.json      --today 2026-06-23
python -m idp.cli --config sample_data/process_hipotecario.json --case sample_data/case_straddle.json --today 2026-06-23
```

- `case_good` → **CUMPLE**
- `case_bad` → **NO CUMPLE** (income clearly below threshold, high confidence — a clean fail)
- `case_straddle` → **NO CUMPLE / UNVERIFIED** — income ~30,500 would pass, but OCR confidence is
  0.60 and the uncertainty band crosses the 30,000 threshold, so it **fails closed** and is flagged
  for the banker. Correcting it (and re-running) is what produces a golden-set entry.

## Tests
```bash
cd app && python -m unittest discover -s tests -v
```

## Structure
| Module | Role |
|---|---|
| `idp/models.py` | dataclasses: ExtractedField, DerivedFact, RuleResult, Verdict |
| `idp/extraction.py` | `StubExtractor` (offline) · `BedrockExtractor` (Textract+Bedrock, prod) |
| `idp/primitives.py` | capabilities layer (engineering-owned): age, 3-mo income, stability, ownership |
| `idp/inference.py` | eval-time inference: `LocalInference` (offline) · `BedrockInference` (pinned model) |
| `idp/ruleengine.py` | compose facts, evaluate rules, **confidence/straddle policy**, verdict |
| `idp/pipeline.py` | orchestrator (local equivalent of the Step Functions run) |
| `idp/store.py` | `LocalStore` (JSON + append-only audit log); DynamoDB/S3 plugs in behind it |
| `idp/cli.py` | run a case, print verdict + provenance |

## Production wiring
Set `extractor=BedrockExtractor(...)` and `inference=BedrockInference(model_id=...)` in `run_case`,
swap `LocalStore` for the DynamoDB/S3 store, and the Lambda handlers in `infra/terraform/lambda_src/`
import this package (bundle `app/idp` into each function zip via a build step / Lambda layer).
Models are pinned via the Terraform `ie_model_id` / `inferential_model_id` variables.
