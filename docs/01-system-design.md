# System Design Document — IDP Platform for Banking Product Eligibility

> Intelligent Document Processing platform. A banker uploads a client's documents for a
> banking product (mortgage, auto loan, PLD loan, credit card, insurance…). The platform
> extracts key fields, runs the product's business rules, and returns a single verdict:
> **¿el cliente cumple las reglas o no?** — with the per-rule reasons and full provenance.

**Status:** Design locked after a requirements-grilling pass. The original brief contained
synthetic interview targets (60 PDFs/s, multi-tenant, conversational layer) that were
superseded by the real operating point. See `client-reqs.txt` for the annotated trail.

---

## 1. Scope & operating point (post-grilling)

| Dimension | Decision |
|---|---|
| **Actor** | The **banker** is the only uploader and the only human-in-the-loop. Client comms (WhatsApp) are handled manually by the banker — **out of system scope**. |
| **Unit of work** | A **run** = one banking process for one client = ~12 documents, processed as a **one-shot batch**. No long-lived case state machine; if documents are missing/bad, the banker re-runs. |
| **Tenancy** | **Single bank.** No cross-tenant isolation. "Multitenancy" collapses to (a) per-**business-process** configuration and (b) **RBAC** among bank employees. |
| **Load** | ~4 clients concurrent at peak (~48 docs in flight), ~50k PDFs/month aggregate. Peak ≈ **0.4 docs/s**. |
| **SLO — processing** | **P95 < 2 min per run**, covering extraction + deterministic + cross-document validation → verdict. Async backend. |
| **SLO — read** | Verdict + provenance read **< 400 ms** (indexed read, no LLM). |
| **Out of scope** | Conversational layer, text-to-SQL, cross-case analytics, WhatsApp integration, multi-tenant isolation. |
| **AI provider** | Amazon **Bedrock** (Claude) for IE and inferential rules; **Textract** for OCR. Assume ~20% rate-limit/timeout — absorbed by retries within the 2-min budget. |

---

## 2. C4 — Level 1: System Context

```mermaid
C4Context
title System Context — IDP Eligibility Platform
Person(banker, "Banker", "Uploads client docs, reads verdict, verifies decision-flipping low-confidence fields")
Person(bizmgr, "Business Manager", "Authors/edits business rules per process (gated)")
Person(auditor, "Auditor / Compliance", "Reads provenance, samples cases, runs system audits")
System(idp, "IDP Eligibility Platform", "Extracts fields, evaluates per-process rules, returns cumple/no-cumple + provenance")
System_Ext(bedrock, "Amazon Bedrock (Claude)", "IE extraction + inferential rules")
System_Ext(textract, "Amazon Textract", "OCR / document text + forms")
Rel(banker, idp, "Uploads PDFs, triggers run, reads verdict", "HTTPS")
Rel(bizmgr, idp, "Models rules (with AI helper)", "HTTPS")
Rel(auditor, idp, "Queries provenance, audit samples", "HTTPS")
Rel(idp, textract, "OCR", "AWS SDK")
Rel(idp, bedrock, "Extract fields / inferential verdicts", "AWS SDK")
```

---

## 3. C4 — Level 2: Containers

```mermaid
C4Container
title Container Diagram — IDP Eligibility Platform
Person(banker, "Banker")
Person(bizmgr, "Business Manager")
Person(auditor, "Auditor")

System_Boundary(idp, "IDP Platform (single AWS account, single bank)") {
  Container(spa, "Web App", "React SPA on S3+CloudFront", "Upload, run, verdict view, rule authoring UI")
  Container(api, "API", "API Gateway (HTTP) + Cognito authorizer", "AuthN/Z, RBAC by Cognito group")
  Container(ingest, "Ingestion Lambda", "Lambda", "Presigned upload, run registration, manifest check")
  Container(orch, "Run Orchestrator", "Step Functions", "Per-run state machine: extract -> derive -> validate -> verdict")
  Container(extract, "Extraction Workers", "Lambda (Map)", "Textract OCR + Bedrock IE -> normalized fields + confidence")
  Container(derive, "Capabilities/Derivation", "Lambda", "Aggregations, classifiers, cross-doc entity match")
  Container(validate, "Rule Engine", "Lambda", "Deterministic + cross-doc + eval-time Bedrock; verdict + warnings")
  Container(authoring, "Rule Authoring Service", "Lambda/Fargate (LangGraph)", "AI-assisted rule modeling -> reviewable rule artifact")
  Container(readapi, "Read API", "Lambda", "Verdict + provenance reads < 400ms")
  ContainerDb(ddb, "Operational Store", "DynamoDB", "Runs, docs, fields, rule results, rules, golden set")
  ContainerDb(s3raw, "Document Store", "S3 (KMS, versioned)", "Raw PDFs")
  ContainerDb(s3audit, "Audit Store (WORM)", "S3 Object Lock", "Immutable provenance records")
  Container(queue, "Work Queue", "SQS + DLQ", "Buffering + retry of AI calls")
  Container(obs, "Observability", "CloudWatch + X-Ray", "Metrics, traces, alarms, dashboards")
}
System_Ext(bedrock, "Amazon Bedrock (Claude)")
System_Ext(textract, "Amazon Textract")

Rel(banker, spa, "Uses", "HTTPS")
Rel(bizmgr, spa, "Authors rules", "HTTPS")
Rel(auditor, spa, "Audits", "HTTPS")
Rel(spa, api, "Calls", "JSON/HTTPS")
Rel(api, ingest, "Upload/Run", "")
Rel(api, readapi, "Verdict/Provenance", "")
Rel(api, authoring, "Rule modeling", "")
Rel(ingest, s3raw, "Presigned PUT", "")
Rel(ingest, orch, "Start run", "")
Rel(orch, extract, "Per-doc (Map)", "")
Rel(extract, textract, "OCR", "")
Rel(extract, bedrock, "IE", "")
Rel(extract, queue, "Retry on throttle", "")
Rel(orch, derive, "Derive facts", "")
Rel(orch, validate, "Evaluate rules", "")
Rel(validate, bedrock, "Inferential rules", "")
Rel(validate, ddb, "Results + verdict", "")
Rel(validate, s3audit, "Immutable provenance", "")
Rel(readapi, ddb, "Read", "")
Rel(authoring, bedrock, "Authoring agent", "")
Rel(authoring, ddb, "Rule artifacts (versioned)", "")
```

---

## 4. Sequence flows

### 4.1 Validation run (the core flow)

```mermaid
sequenceDiagram
    autonumber
    participant B as Banker (SPA)
    participant API as API GW + Cognito
    participant ING as Ingestion Lambda
    participant S3 as S3 (raw, KMS)
    participant SF as Step Functions
    participant EX as Extraction (Map)
    participant TX as Textract
    participant BR as Bedrock
    participant DV as Derivation
    participant RE as Rule Engine
    participant DDB as DynamoDB
    participant AUD as S3 Audit (WORM)

    B->>API: POST /runs (process_type, doc metadata)
    API->>ING: authZ (Cognito group=banker) + create run
    ING->>S3: return presigned PUT urls
    B->>S3: upload PDFs
    B->>API: POST /runs/{id}/submit
    API->>ING: validate required-docs manifest
    ING->>SF: StartExecution(run_id)
    par per document
        SF->>EX: extract(doc)
        EX->>TX: OCR
        EX->>BR: IE -> fields + confidence
        Note over EX,BR: 20% throttle -> retry w/ backoff (SQS/Step retry)
        EX->>DDB: store fields (attempt-versioned)
    end
    SF->>DV: derive facts (aggregations, classifiers, entity match)
    DV->>DDB: store derived facts + method + confidence
    SF->>RE: evaluate rule_set(process_type, version)
    RE->>BR: inferential rules (pinned model) -> verdict + confidence
    RE->>RE: confidence policy (decision-flipping? -> UNVERIFIED)
    RE->>DDB: rule results + verdict + warnings
    RE->>AUD: immutable provenance (rule@ver, model@ver, prompt/response/conf)
    B->>API: GET /runs/{id} (poll, < 2 min)
    API->>DDB: read verdict + breakdown
    API-->>B: CUMPLE / NO CUMPLE + per-rule reasons + warnings
```

### 4.2 Rule authoring (off the hot path)

```mermaid
sequenceDiagram
    autonumber
    participant M as Business Manager
    participant API as API GW + Cognito
    participant AU as Authoring Service (LangGraph)
    participant BR as Bedrock
    participant DDB as DynamoDB (rules)

    M->>API: "ingreso estable >= 30k últimos 3 meses" (NL)
    API->>AU: authZ (group=business-manager)
    AU->>BR: agent: map intent -> primitives + thresholds
    AU-->>M: proposed rule artifact (composition) + explanation
    M->>API: review + approve
    API->>DDB: persist rule v(N+1), status=DRAFT
    M->>API: publish
    API->>DDB: activate rule_set version (next runs use it)
```

### 4.3 Decision-flipping low-confidence correction → golden set

```mermaid
sequenceDiagram
    autonumber
    participant RE as Rule Engine
    participant B as Banker
    participant DDB as DynamoDB
    participant GS as Golden Set

    RE->>RE: field is decision-critical AND uncertainty straddles threshold
    RE->>DDB: verdict = NO CUMPLE (fail-closed), mark field UNVERIFIED (rojo)
    B->>DDB: open run, correct the field value
    DDB->>GS: store (doc, field, region, corrected_value, verified_by, ts) VERIFIED
    B->>RE: re-run with corrected value -> final verdict
```

---

## 5. Key decisions & trade-offs

| Decision | Chosen | Rejected | Why / trade-off |
|---|---|---|---|
| Processing model | **Async, one-shot batch per run** | Sync request/response; long-lived case state machine | Async ACK + poll fits the 2-min budget; "banker re-runs" removes the need for durable case orchestration (simpler, cheaper). Cost: no automatic resume — acceptable per banker workflow. |
| Compute | **Serverless (Lambda/Step Functions/SQS)** | Provisioned worker fleet / ECS always-on | Peak is ~0.4 docs/s; scales to ~zero at idle. No warm fleet → big cost saving. Cold start (≤ few s) is negligible vs 2-min budget. |
| Rule representation | **Data/DSL, two-layer** (engineering primitives × business composition), tenant-editable, versioned | Hard-coded rules; one flat predicate language | Satisfies "business user edits rules in real time" without deploys. Two layers because real rules (3-mo income classification, ownership match) are *derived computations*, not field predicates. Cost: must build a primitive library + sandbox. |
| Rule "real-time" | **Next submission uses the new published version immediately** | Reprocess in-flight runs; nightly batch | Versioned activation = real-time for new runs, with a clean audit anchor (each run pins `rule_set@version`). |
| Inference at eval time | **Direct Bedrock call, pinned model, structured output, no agent loop** | LangChain agent on hot path | Latency/cost/auditability. An autonomous loop is non-reproducible and slow; a pinned single call is attestable. |
| Rule authoring AI | **LangGraph agent, off hot path; generates a reviewable artifact** | AI evaluates rules live | Authoring-time AI is safe and auditable; eval-time LLM reserved for genuinely inferential rules only. |
| Observability vendor | **CloudWatch/X-Ray in-account** | LangSmith / 3rd-party SaaS | Bank PII must not leave AWS; the audit system-of-record is our own store, never an observability vendor. |
| Human-in-the-loop | **None by default; fail-closed `UNVERIFIED` only on decision-flipping low confidence** | Verify every low-confidence field | Verifying every field is too much work and low value; only the ~1–2% that flip the verdict matter. Cost: silent confident-wrong errors → mitigated by random-sample audit (§8, eval plan). |
| Audit store | **DynamoDB (fast read) + S3 Object Lock (WORM immutable)** | DynamoDB only | WORM gives true tamper-evidence for regulators; DynamoDB gives < 400 ms reads. |

---

## 6. Data model & provenance

**Partition axes:** `process_type` (hipotecario | vehicular | pld | tarjeta | seguro …) × `case_id`/`run_id`. Access scope derived from the authenticated Cognito identity — never from a client header.

| Entity | Key | Notes |
|---|---|---|
| `process_config` | PK `process_type`, SK `version` | Required-documents manifest + active rule_set version pointer |
| `rules` | PK `process_type`, SK `version#rule_id` | `{type: deterministic\|probabilistic\|inferential, composition, threshold, confidence_threshold, decision_critical}` |
| `runs` | PK `run_id` | `{process_type, rule_set_version, banker_id, status, attempt_no, verdict, created_at}` |
| `documents` | PK `run_id`, SK `doc_id` | `{s3_key, doc_type, ocr_confidence, attempt_no}` |
| `extracted_fields` | PK `run_id`, SK `doc_id#field#attempt` | `{value, confidence, source_region, model_version}` — **per-attempt versioned** |
| `derived_facts` | PK `run_id`, SK `fact_name` | `{value, method, confidence, inputs[]}` |
| `rule_results` | PK `run_id`, SK `rule_id#attempt` | `{pass, reason, evidence[], confidence, model_version?, prompt?, response?, unverified}` |
| `golden_set` | PK `doc_type#field`, SK `entry_id` | `{value, source: banker_correction\|random_sample, verified_by, ts, doc_region}` |

**Provenance guarantees (auditable y trazable):**
- Every **run is retained**, including abandoned/failed ones.
- Every extraction and rule result is **per-attempt versioned** — `document v1 failed rule R@v7 at 10:03; v2 passed R@v7 at 10:06`.
- Inferential results store `model@version + prompt + response + confidence`, so an LLM verdict is as attestable years later as `age >= 18`.
- A copy of each verdict + provenance bundle is written to **S3 with Object Lock (WORM)**; DynamoDB IAM grants exclude `DeleteItem` on audit tables; PITR enabled.

---

## 7. Reliability & cost estimates

**Reliability**
- **AI instability (~20%):** SQS + Step Functions retry with exponential backoff + jitter; DLQ for poison messages. The 2-min budget comfortably absorbs 2–3 retries.
- **Model fallback:** a secondary Bedrock model/region as fallback if the primary is throttled (configurable per stage).
- **Idempotency:** `run_id`/`attempt_no` makes retries safe; extraction is deterministic-keyed.
- **No backpressure crisis:** at ~0.4 docs/s, queue depth alarms are precautionary, not load-bearing.

**Cost (order-of-magnitude, ~50k docs/month, ~3 pages avg)**

| Component | Assumption | ~Monthly |
|---|---|---|
| Textract | ~150k pages, AnalyzeDocument | ~$200–400 |
| Bedrock (IE + inferential) | ~100k calls, fast model (Haiku-class) for IE, Sonnet-class for hard rules | ~$150–500 |
| Lambda + Step Functions | ~50k executions, short | < $50 |
| DynamoDB (on-demand) + S3 | low volume | < $50 |
| CloudFront/API GW/CloudWatch | low volume | < $50 |
| **Total** | | **~$0.5k–1.1k/month**, scaling toward ~$0 at idle |

> Pin exact Bedrock model IDs/versions at deploy time (do not hard-code possibly-stale ARNs in design); prefer the latest fast Claude (Haiku-class) for IE and a stronger Claude (Sonnet/Opus-class) for hard inferential rules.

---

## 8. Security & compliance

- **AuthN/Z:** Amazon Cognito user pool; **RBAC via Cognito groups** → `banker`, `business-manager`, `auditor`, `admin`. Scope resolved server-side from JWT claims by the API Gateway authorizer — **never trusted from a client header**.
- **Least privilege:** one IAM role per Lambda; rule-authoring write paths restricted to `business-manager`; audit tables deny `Delete*`.
- **Encryption:** KMS CMK for S3 (raw + audit) and DynamoDB; TLS in transit; presigned URLs short-lived.
- **PII:** stays in-account; no third-party observability/eval SaaS. CloudTrail on all data-plane access.
- **Immutability:** S3 Object Lock (compliance mode) on the audit store for WORM provenance.
- **Single-tenant simplification:** no cross-tenant isolation logic (and therefore no cross-tenant leak surface).

---

## 9. Observability strategy

- **Traces:** X-Ray across API → Step Functions → Lambda → Bedrock/Textract; per-run trace id.
- **Metrics (CloudWatch):** processing P95 per run, read-API P95, Bedrock/Textract throttle & error rate, retry count, DLQ depth, **low-confidence warning rate per field/rule**, `UNVERIFIED` rate, cost per run.
- **Dashboards:** one operational (latency/errors/cost), one **quality** (warning-rate trend, golden-set accuracy, drift signals).
- **Alarms:** processing P95 > 2 min, DLQ > 0, Bedrock error rate > threshold, warning-rate spike (drift), monthly cost anomaly.
- **Audit feedback loop:** the warned cases + the random high-confidence sample are the quality signal (see AI/IE & Evaluation Plan).
