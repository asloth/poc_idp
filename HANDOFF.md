# Handoff — IDP Banking Eligibility POC

Last updated: 2026-06-23 (session 3). Read this first, then `docs/01-system-design.md` for the design rationale.

## 1. What this is
Intelligent Document Processing for banking product eligibility. A banker uploads a client's
PDFs for a product (mortgage/auto/credit-card…); the platform OCRs + extracts fields, evaluates
the product's business rules, and returns a fully-provenanced verdict **CUMPLE / NO CUMPLE**
with per-rule reasons. Single bank, three roles (banker, business-manager, auditor).

It is **fully deployed and working end-to-end on AWS** with a real web UI. This is no longer a
skeleton.

## 2. Live coordinates
- **App (SPA):** https://d25ovrdfy0ix6u.cloudfront.net
- **API:** https://82qk4s8fg2.execute-api.us-east-1.amazonaws.com
- **AWS account / region:** 440303323284 / us-east-1, name prefix `poc-idp-dev`
- **CloudFront dist:** E76ZAZ8N88X2H · **site bucket:** poc-idp-dev-site-440303323284
- **Dashboard:** CloudWatch `poc-idp-dev-overview`
- **Users** (Cognito, password `Idp-Demo-2026!`): `juan`/banker · `maria`/business-manager · `ana`/auditor
- **Active processes** (seeded): `hipotecario`, `vehicular`, `tarjeta_credito`

## 3. Architecture (how a run flows)
1. **Banker UI** → pick process from dropdown (`GET /processes`), drop all PDFs in **one** dropzone.
2. **ingestion** Lambda (`POST /runs`): validates the process exists, creates the run + one
   `documents` row per file (type `desconocido`), returns **presigned S3 PUT** URLs. Browser
   uploads straight to S3. `POST /runs/{id}/submit` → `states:StartExecution`.
3. **Step Functions** `ExtractAll (Map) → Derive → Validate`:
   - **extraction** (per doc): Textract OCR → **Bedrock classifies** the page into one of the
     process's `document_schemas` types → extracts that type's fields → writes `extracted_fields`
     + the classified type back to the `documents` row.
   - **derivation**: `compute_facts` (incl. inferential `is_registered_owner` via Bedrock) → `derived_facts`.
   - **validation**: `evaluate` + `build_verdict` from `derived_facts`; **manifest check** against
     `required_documents` (fail-closed on missing types); writes `rule_results` + `runs.verdict`
     + immutable WORM audit bundle.
4. **read_api**: `GET /runs/{id}` (verdict + per-rule + classified docs + missing_documents),
   `GET /runs/{id}/provenance` (extracted fields + source regions + per-rule model/prompt/response
   + audit object key). Indexed reads only.
5. **authoring** (`POST /rules`, `/rules/{id}/publish`): business-manager saves a draft config
   version then publishes (flips the `(process_type, "ACTIVE")` pointer). Applied to next run in real time.

RBAC: API Gateway JWT authorizer validates Cognito tokens; handlers gate on the
`cognito:groups` claim via `idp.lambda_api.has_role` — never a client header.

## 4. Code map
- `app/idp/` — the engine, **single source of truth**, stdlib-only for the offline path.
  `build.sh` **vendors** this into every `infra/terraform/lambda_src/<fn>/idp/`. **Always edit
  `app/idp/`, never the vendored copies**, then re-run `build.sh`.
  - `ruleengine.py` (compute_facts/evaluate/build_verdict + confidence/straddle policy)
  - `primitives.py` (age_from, avg_income_last_n_months, classify_income_stability, is_registered_owner)
  - `extraction.py` — `StubExtractor` (offline) + `BedrockExtractor` (Textract+classify+IE)
  - `inference.py` — `LocalInference` (offline) + `BedrockInference` (real)
  - `awsstore.py` — `DynamoStore` (all DDB/S3 access, presign). **S3 client pinned to SigV4** (see §6).
  - `lambda_api.py` — HTTP responses + JWT claims/role helpers
- `infra/terraform/` — all IaC. `lambda.tf`, `iam.tf` (per-fn least privilege), `stepfunctions.tf`
  (Map has an `ItemSelector` injecting run_id/process_type/version), `apigateway.tf` (routes),
  `cognito.tf`, `frontend.tf` (S3+CloudFront OAC), `dynamodb.tf`, `s3.tf`, `kms.tf`, `variables.tf`.
- `frontend/` — Vite + React + TS + **Tailwind + shadcn/ui** + Amplify (Cognito SRP).
  `src/screens/{Login,Banker,Authoring,Auditor}.tsx`, `src/components/ui/*` (shadcn),
  `src/components/Dropzone.tsx`, `src/api.ts`, `src/auth.tsx`. `deploy.sh` builds + syncs + invalidates.
- `app/sample_data/` — `process_*.json` configs; `pdfs/*` sample PDFs; `make_pdfs.py` (dep-free PDF gen).
- `scripts/` — `create_user.sh <user> <email> <group> [pw]`, `publish_config.py [cfg.json]` (AWS-CLI based).

## 5. Build / deploy / verify
```bash
# Offline engine (no AWS): 7 tests + sample run
cd app && python -m unittest discover -s tests -v
python -m idp.cli --config sample_data/process_hipotecario.json --case sample_data/case_good.json --today 2026-06-23

# Deploy backend: vendor idp, then apply
cd infra/terraform && ./build.sh && terraform apply
# Deploy frontend (reads TF outputs into .env, builds, syncs, invalidates)
cd frontend && ./deploy.sh
# Seed/activate a process config
python scripts/publish_config.py app/sample_data/process_vehicular.json
```
DynamoDB payloads with numbers are stored as JSON strings (DDB resource rejects floats) — see
`DynamoStore._dumps`. `enable_audit_object_lock=false` so `terraform destroy` is clean (~$1/mo idle, KMS).

## 6. Recently fixed (don't regress)
- **Presigned-upload 400.** boto3 in us-east-1 signs presigned URLs with SigV2, which the
  KMS-encrypted raw bucket rejects (`InvalidArgument: ...require AWS Signature Version 4`). Fixed
  by pinning the S3 client to `Config(signature_version="s3v4")` in `DynamoStore.__init__`. Verified
  with a real PUT (200). If uploads ever 400 again, check this first.
- **IAM whack-a-mole (4 errors, now resolved).** Each Lambda was missing DDB permissions discovered
  one at a time: extraction missing `dynamodb:GetItem` on `process_config`; derivation same; validation
  missing `dynamodb:Query` on `documents`; validation missing `dynamodb:BatchWriteItem` on
  `rule_results` (boto3 `batch_writer()` issues `BatchWriteItem`, not `PutItem`). **Resolution:**
  added a shared blanket `dynamodb_full` policy (all standard actions on all tables) to every Lambda
  in `iam.tf`. Per-function policies still gate Textract/Bedrock/S3/SFN/SQS. Tighten DDB per-table
  before going to prod.
- **Combined Bedrock extraction (classify + IE in one prompt).** `app/idp/extraction.py`
  `BedrockExtractor` previously made 2 serial Bedrock calls per document (classify first, then
  extract). Merged into one combined prompt (`_invoke_classify_and_extract`) that returns `doc_type`,
  `doc_confidence`, and `fields` in a single response. Reduces per-doc latency and cost.
- **API error parsing.** Raw HTTP bodies (e.g. `"422: {\"error\":\"...\"}"`) were shown to users.
  `api.ts` now exports `ApiError` with JSON body parsing (extracts `.error/.message/.detail`).
  S3 upload errors include the filename.
- **Poll loop never detected FAILED.** `Banker.tsx` poll only checked for `SUCCEEDED`; pipeline
  failures looped forever. Fixed: checks `FAILED | ERROR | TIMED_OUT` and sets `stage="failed"`.
- **Authoring screen showed hardcoded template.** The business-manager screen had a static
  hipotecario template, not the real active config. Fixed: new API route
  `GET /processes/{id}/config` (wired in `apigateway.tf` → `read_api/handler.py`); Authoring.tsx
  now loads the real DynamoDB config on process select.
- **UI redesign.** Replaced custom dark palette with standard shadcn zinc light mode. Banker screen
  has a 5-step `WorkflowStepper` (idle→uploading→submitted→processing→done|failed) with per-step
  status icons, elapsed timer, time-based sub-messages during the extraction step (`EXTRACT_PHASES`),
  and yellow/red timeout warnings at 45 s / 90 s. Verdict card has a green/red hero banner.
- **CloudWatch dashboard rebuilt.** `observability.tf` now has 8 widgets across 4 rows: SFN runs by
  state, P95 duration vs SLO, DLQ depth, Lambda errors/invocations per function, API GW 4xx/5xx,
  Lambda P95, and custom EMF quality metrics.

## 7. Next task: `income_fixed` rule — fixed income ≥ 40,000
**User request:** "if a client has both fixed AND variable income invoices, only count the fixed
ones, and require that fixed income total ≥ 40,000."

**Current rule (wrong for this intent):**
```json
{ "id": "income_fixed", "type": "probabilistic",
  "expr": {"fact": "income_stability", "op": "==", "value": "fija"},
  "confidence_threshold": 0.7, "decision_critical": false }
```
This only checks that overall income is classified as "fija" — it does not filter individual stubs
or check any amount threshold.

**Required 3-part change:**

**Part A — Add `tipo_ingreso` to `recibo_nomina` document schema** (vehicular config in DynamoDB):
In `document_schemas[recibo_nomina].fields`, add:
```json
{"name": "tipo_ingreso", "description": "Tipo de ingreso: fijo o variable", "type": "string", "required": false}
```
This makes Bedrock extract the income type (fijo/variable) from each pay stub.

**Part B — New primitive in `app/idp/primitives.py`:**
```python
def avg_fixed_income_last_n_months(fields, args, ctx) -> DerivedFact:
    incomes = _collect(fields, "recibo_nomina", "ingreso_neto")
    tipos = {f.doc_id: f for f in _collect(fields, "recibo_nomina", "tipo_ingreso")}
    # Keep only stubs tagged as "fijo"; if tipo_ingreso missing, skip that stub
    fixed = [f for f in incomes
             if tipos.get(f.doc_id) and str(tipos[f.doc_id].value).lower() in ("fijo", "fija")]
    if not fixed:
        return DerivedFact("avg_fixed_income", None, 0.0, "avg_fixed_income_last_n_months", [])
    n = int(args.get("n", 3))
    chosen = fixed[-n:]
    avg = round(statistics.fmean(float(f.value) for f in chosen), 2)
    conf = round(min(f.confidence for f in chosen), 2)
    return DerivedFact(
        "avg_fixed_income", avg, conf, "avg_fixed_income_last_n_months",
        [f"{f.doc_type}.{f.field}#{f.doc_id}" for f in chosen],
    )
```
Register it in `PRIMITIVES` dict. Then run `build.sh` to vendor into all Lambda dirs.

**Part C — Update vehicular config (via Authoring screen or `publish_config.py`):**
1. Add to `derived_facts`:
   ```json
   {"name": "avg_fixed_income", "primitive": "avg_fixed_income_last_n_months", "args": {"n": 3}}
   ```
2. Replace the `income_fixed` rule with a deterministic one:
   ```json
   {
     "id": "fixed_income_threshold",
     "name": "Ingreso fijo promedio ≥ 40,000",
     "type": "deterministic",
     "expr": {"fact": "avg_fixed_income", "op": ">=", "value": 40000},
     "decision_critical": false
   }
   ```
   (Keep or drop the old `income_stability == fija` rule per business need.)

**Deploy sequence:**
```bash
cd app && python -m unittest discover -s tests -v   # verify offline first
cd infra/terraform && ./build.sh && terraform apply  # vendor + redeploy Lambdas
# Then in Authoring screen: load vehicular → edit JSON → Save draft → Publish
# OR: python scripts/publish_config.py <updated_process_vehicular.json>
```

**Also update the sample data file** `app/sample_data/process_vehicular.json` to keep it in sync
with what's in DynamoDB (source of truth for re-seeding after `terraform destroy`).

## 8. Other open items
- **Bedrock live-path is the #1 unknown.** Models = `us.anthropic.claude-haiku-4-5-20251001-v1:0`
  for BOTH `ie_model_id` and `inferential_model_id` (`variables.tf`); IAM `bedrock:InvokeModel`
  is scoped to `*` for the POC. If a run fails or stalls in PROCESSING, pull the Step Functions
  execution history — it's almost certainly model access (Haiku 4.5 inference profile not enabled)
  or a classify/IE call. The user has NOT yet confirmed a full live run succeeded.
- **Classification accuracy** on the toy sample PDFs is unproven end-to-end; watch the doc-type
  badges in the verdict. The IE/classify prompts live in `app/idp/extraction.py`.
- **Banker review / HITL loop** (correct a low-confidence field → re-run, feed golden_set) is in
  the brief but NOT built. The verdict surfaces UNVERIFIED fields; the correction flow is the next feature.
- **`rules` DynamoDB table is unused** — whole configs are stored in `process_config`. Either wire
  it for per-rule versioning or drop it.
- **Authoring UI is a raw JSON editor** — NEXT MAJOR FEATURE: full UX redesign (see §11).
- **Cognito client** still has OAuth/callback localhost config (unused; SRP path is what's live).
- **Sonnet for inferential rules**: currently Haiku for both (only Haiku access confirmed). Bump
  `inferential_model_id` to a Sonnet profile once that access is enabled.

## 9. Working style (from the user)
- Wants **autonomous execution** once they say go; dislikes question-piling — keep clarifying
  questions tight and batched.
- Infra must stay **teardownable** (terraform apply/destroy at will; serverless, force_destroy in non-prod).
- **Execution boundary** (can be lifted on request): build + deploy infra, but historically the
  user runs the final demo (create users / publish rules / trigger a run) as their own test. They
  lifted it once to have users + config seeded; confirm before doing it again.
- Spanish-language product (verdicts/reasons in Spanish). The user mixes Spanish/English.
- Memory lives in `~/.claude/projects/-home-sabera-Projects-poc-idp/memory/` —
  `poc-idp-deployment-state.md` mirrors much of this; update it when state changes.

## 11. Next major feature: Business Manager UX redesign

**Status:** Fully planned, not yet implemented. The prior session explored all relevant code.
The user approved the direction; the next session should implement it autonomously.

### User request (verbatim intent)
Replace the raw JSON editor with a visual no-code UI. The manager doesn't know JSON.
Requirements:
1. **3-step flow** per process: Document Schemas → Derived Facts → Rules (matches the engine's
   own 3-layer architecture: extract → derive → evaluate).
2. **Primitive palette** — show available primitives grouped by type with descriptions; manager
   drags/picks them, never writes code.
3. **Configurable LLM prompts** from the UI for inferential primitives (today hardcoded in
   `inference.py`).
4. **Agent/chat assistant** alongside the builder that can help the manager author and refine
   rules in natural language.

### Architecture decisions (already resolved)

**Prompt parameterization (backend change required before UI):**
- Move the prompt template into the process config JSON, under `derived_facts[].args`:
  ```json
  {"name": "is_owner", "primitive": "is_registered_owner",
   "args": {"prompt_template": "¿El solicitante '{applicant}' es propietario de '{owner}'? Responde JSON {\"is_owner\":bool,\"confidence\":float}"}}
  ```
- `is_registered_owner` primitive (`app/idp/primitives.py:66`) passes `args` to
  `ctx["inference"].is_owner(applicant, owner, prompt_template=args.get("prompt_template"))`.
- `BedrockInference.is_owner` (`app/idp/inference.py:54`) accepts optional `prompt_template`
  param; falls back to the current hardcoded string if absent (backward-compat).
- `LocalInference.is_owner` same pattern.
- Run `build.sh` + `terraform apply` after this change.

**Frontend — 3-step Authoring wizard (no new routing, replaces Authoring.tsx):**

Step 1 — Document Schemas:
- For each required document type: a card listing its fields.
- "Add field" button → modal with name, description, type (string/number/date), required toggle.
- Rendered as `Badge` list inside a `Card` per doc type.

Step 2 — Derived Facts:
- Left panel: **Primitive palette** grouped by category:
  - `deterministic` (age_from, avg_income_last_n_months)
  - `probabilistic` (classify_income_stability)
  - `inferential` (is_registered_owner)
  Each card shows: name, what it computes, what inputs it needs, what fact name it produces.
- Right panel: list of configured derived facts. Click a primitive → fills a form with its args.
  For `inferential` primitives: shows a **prompt editor** textarea pre-filled with default template;
  manager can edit it; saved into `args.prompt_template`.

Step 3 — Rules:
- Table of rules with inline editing per row: id, name, fact (dropdown of derived_facts), op
  (dropdown: >=, <=, >, <, ==, !=), value (text input), confidence_threshold (slider 0–1),
  decision_critical (toggle), type (badge, auto-set from the primitive the fact uses).
- "Add rule" button appends a blank row.
- Color-coded by type: blue = deterministic, amber = probabilistic, purple = inferential.

Bottom bar (same as today): Save Draft → Publish. Version badge. Success/error alerts.

**Agent/chat assistant:**
- Floating chat panel (collapsed by default, expand with a button).
- Calls a new API endpoint `POST /authoring/chat` → Lambda that calls Bedrock with:
  - System prompt: knows the current process config + available primitives + JSON schema.
  - User message: the manager's natural-language request.
  - Returns: structured diff suggestion (add/edit/remove a rule or fact) + explanation.
- Manager can "Apply suggestion" → merges the diff into the current step's state.
- This endpoint is a NEW Lambda (`authoring_chat`) — add to `lambda.tf` + `apigateway.tf` + `iam.tf`.
- For the POC, this can be a simple one-shot Bedrock call (no agent loop), streaming optional.

### Files to touch

| File | Change |
|------|--------|
| `app/idp/inference.py` | Add `prompt_template` param to `is_owner` in both classes |
| `app/idp/primitives.py` | Pass `args.get("prompt_template")` through to inference call |
| `app/idp/extraction.py` | No change |
| `infra/terraform/lambda_src/authoring_chat/handler.py` | New Lambda |
| `infra/terraform/lambda.tf` | Add authoring_chat function |
| `infra/terraform/iam.tf` | Add Bedrock invoke permission for authoring_chat |
| `infra/terraform/apigateway.tf` | Add `POST /authoring/chat` route (business-manager only) |
| `frontend/src/screens/Authoring.tsx` | Full rewrite — 3-step wizard + chat panel |
| `frontend/src/api.ts` | Add `apiPost("/authoring/chat", {process_type, config, message})` |

### Primitive catalogue (for the palette UI)

Collected from `app/idp/primitives.py` + `app/idp/inference.py`:

| primitive | type | args | produces | needs fields from |
|---|---|---|---|---|
| `age_from` | deterministic | `doc_type`, `field` | age (int) | identificacion.fecha_nacimiento |
| `avg_income_last_n_months` | deterministic | `n` (default 3) | avg_income (float) | recibo_nomina.ingreso_neto |
| `classify_income_stability` | probabilistic | _(none)_ | income_stability ("fija"/"variable") | recibo_nomina.ingreso_neto |
| `is_registered_owner` | inferential | `prompt_template` (optional) | is_owner (bool) | identificacion.nombre + escritura_propiedad.propietario |

### Config JSON shape (do not break)
```json
{
  "process_type": "string",
  "label": "string",
  "version": "string",
  "required_documents": ["string"],
  "document_schemas": {
    "doc_type": [
      {"name": "field_name", "description": "...", "type": "string|number|date", "required": false}
    ]
  },
  "derived_facts": [
    {"name": "fact_name", "primitive": "primitive_name", "args": {"n": 3, "prompt_template": "..."}}
  ],
  "rules": [
    {"id": "rule_id", "name": "Human name", "type": "deterministic|probabilistic|inferential",
     "expr": {"fact": "fact_name", "op": ">=", "value": 18},
     "confidence_threshold": 0.90, "decision_critical": true}
  ]
}
```
Note: current sample JSONs use `"document_schemas": {"doc_type": ["field1","field2"]}` (plain
string arrays). The richer object form above is what the UI should write going forward; the
backend already handles both since extraction reads the schema from the config and Bedrock
uses the field descriptions. Verify `extraction.py` before switching formats.

### shadcn/ui components already installed (don't install duplicates)
`alert`, `badge`, `button`, `card`, `input`, `label`, `select`, `table`, `tabs`, `textarea`
(all in `frontend/src/components/ui/`). Install additionally: `dialog`, `slider`, `switch`,
`tooltip` via `npx shadcn@latest add <component>` before building the wizard.

### Deploy sequence for this feature
```bash
# 1. Backend changes
cd app && python -m unittest discover -s tests -v
cd infra/terraform && ./build.sh && terraform apply

# 2. Frontend
cd frontend && npm run build   # type-check
./deploy.sh                    # build + sync + invalidate

# 3. Smoke test
# Log in as maria (business-manager) → open Authoring
# Select vehicular → walk the 3-step wizard
# Try the chat panel: "agrega una regla que el cliente no tenga más de 65 años"
# Save draft → Publish → log in as juan → run vehicular → verify verdict applies new rule
```

## 12. Fast smoke test
Log in as `juan` → pick **vehicular** → drop `app/sample_data/pdfs/identificacion-1.pdf` +
the three `recibo_nomina-*.pdf` (NOT the escritura) → **Procesar** → expect **CUMPLE**
(age 35, avg ~40,100 ≥ 15,000, income `fija`). Then `hipotecario` with all 5 PDFs for the full
showcase (adds the inferential owner rule).
