# MLOps & Operations

Covers versioning, drift detection, backpressure, and cost controls for the IDP platform.

---

## 1. Versioning (everything that affects a verdict is pinned)

| Artifact | Versioning | Audit linkage |
|---|---|---|
| **Rule set** | `process_type` + monotonically increasing `version`; publish = activate new version (next runs use it). Old versions immutable. | Each run pins `rule_set@version`. |
| **Individual rule** | versioned within the set; `DRAFT → APPROVED → PUBLISHED`. | `rule_results` store `rule@version`. |
| **Bedrock model** | **Pinned model ID + version** per stage; no "latest" alias on the hot path. | Inferential results store `model@version` + prompt + response + confidence. |
| **Capabilities/primitives** | semver, deployed with the app; rules reference a primitive version. | derived facts store `method` (incl. version). |
| **Field schema** | versioned per `doc_type`. | extracted fields store `model_version`. |

**"Real-time rule changes"** = a published version takes effect for the **next** run immediately;
in-flight/past runs are never silently re-evaluated. This is what makes audit deterministic.

---

## 2. Drift detection

No live banker-override signal exists (HITL is minimal by design), so drift detection leans on:

1. **Warning-rate / `UNVERIFIED`-rate trend** per field & rule — a rising rate signals extraction
   or rule drift (new document layouts, model behavior change). CloudWatch alarm on spike.
2. **Golden-set regression** — nightly accuracy on accumulated labels; alert on regression.
3. **Random high-confidence audit sample (~1%)** — catches confident-but-wrong errors that never
   raise a warning; feeds the true accuracy estimate and confidence **recalibration**.
4. **Model-promotion gate** — any new pinned Bedrock model version must **pass the golden set**
   (extraction + inferential agreement) before it can be promoted to the eval-time path.

Confidence thresholds are **recalibrated from the golden set**, not static guesses.

---

## 3. Backpressure & reliability

- **AI provider ~20% throttle/timeout:** SQS buffering + Step Functions retry (exponential
  backoff + jitter), bounded by the 2-min budget; DLQ for poison messages with an ops alarm.
- **Fallback model/region** for sustained throttling (configurable per stage).
- **Concurrency caps** on extraction Lambdas to respect Bedrock/Textract account quotas and avoid
  self-inflicted throttling; reserved concurrency keeps the read API isolated from batch load.
- At ~0.4 docs/s peak, queue depth is precautionary — backpressure is a safety net, not a hot path.
- **Idempotency** via `run_id`/`attempt_no` makes every retry safe.

---

## 4. Cost controls

- **Serverless scale-to-zero** — no idle fleet (the dominant cost lever given 3000:1 burst ratio).
- **Model tiering** — fast/cheap Claude (Haiku-class) for routine IE; stronger model only for hard
  inferential rules. Route by rule type.
- **Skip-the-LLM gates** — deterministic rules never call Bedrock; inferential calls only when a
  rule genuinely needs one.
- **Textract scoping** — request only the analysis features a `doc_type` needs.
- **Cost observability** — cost-per-run metric, per-`process_type` cost attribution, monthly
  anomaly alarm (AWS Budgets + CloudWatch).
- **Caching** — identical re-runs of an unchanged document reuse extracted fields (keyed by
  document hash) to avoid repeat OCR/IE spend.

---

## 5. Environments & teardown

- **IaC: Terraform** (`infra/terraform/`). The whole stack is `terraform apply` to stand up and
  `terraform destroy` to tear down — explicitly so the environment can be created and deleted
  on demand (dev/POC cost control).
- Stateful resources (S3 audit WORM, DynamoDB audit) are flagged in the README: Object Lock and
  retained tables may require a deliberate force-destroy in non-prod (POC default = destroyable).
- Stages via Terraform workspaces / `var.environment` (`dev` / `prod`).
