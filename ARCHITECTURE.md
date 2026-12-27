# Rescue architecture

One Python process serves the desk, customer channel and evaluation API. It owns the TMS request budget and background workers. SQLite is the durable boundary. Run server.py from the repository root. The rescue package resolves config/ and frontend/ from its own location. Local .env and relative DB paths use the working directory.

## Request and event flow

```mermaid
flowchart LR
  T[TMS open NDR pages] -->|poll| P[desk.poll]
  P --> C[desk.create]
  E[POST /api/eval/conversations] -->|GET ndr by AWB with supplied key| C
  C --> D[(SQLite)]
  W[Web chat] --> H[rescue.api.Handler]
  M[POST messages] --> H
  O[Operations console] <-->|token on public host| H
  H <--> D
  H --> R[desk.process]
  R -->|STOP| B[Block contact]
  B --> D
  R -->|assistant active| A[agent.turn]
  A -->|PIN check| TMS[TMS sandbox]
  A -->|proposal| D
  A -->|confirmed action| J[desk.submit]
  B --> J
  J -->|save job first| D
  J --> F[desk.finish]
  F -->|Idempotency-Key| TMS
  F -->|accepted, rejected or pending| D
  D --> L[Maintenance every 5 seconds]
  L -->|pending retry| F
  L -->|one reminder then handoff| D
```

The browser polls every 3.5 seconds while visible. The open NDR scan follows next_page and sleeps five minutes between complete scans. Evaluation start uses a targeted lookup instead of waiting for the scan. Keep evaluator tenants separate from the polling tenant. No webhook is registered.

## Data model

| SQLite table | Columns | Purpose |
|---|---|---|
| settings | id integer primary key, salt | Persistent random material for stable HMAC identifiers. Keep it with the database on restore. |
| chats | id text primary key, scope, state, body | One JSON document per scoped NDR. The queue index covers scope and state. |
| blocked | contact text primary key | Contact suppression across shipments for the same tenant key. Uses the AWB if phone is missing. |

The chat ID is a truncated HMAC over scope, tenant credential and NDR ID. Scope is demo, a polling-key digest or eval. The JSON body contains the shipment summary, contact digest, sandbox key, language, timestamps, pending proposal, partially collected fields, job, outcome and ordered events. Each event holds role, text and Unix time. The database contains sensitive chat text and sandbox credentials. Restrict file access, encrypt the underlying disk and exclude backups from Git. Never log the chat URL fragment or request body.

## State and write guarantees

- **Waiting → Active** on a customer turn. One reminder follows the configured quiet interval, then a second interval without a first reply assigns **Human**. Operators can pause and resume the assistant. A human turn never implicitly confirms a proposal.
- **Active → Writing** only after a proposal and confirmation. STOP is immediate and cancels future outreach. One acknowledgement is allowed. If another action is already in flight, the opt-out write follows it. Already accepted bookings cannot be undone through this API.
- **Writing → Rescued / Returned / Stopped** on acceptance. A definitive rejection goes to review or retains local suppression for STOP. An uncertain result keeps the job for retry. A local per-chat lock serializes turns. A random idempotency key is persisted with the payload before the first attempt and reused after restart. This depends on upstream deduplication.
- **Closed** ends abusive conversations without a business write. A confirmed refusal goes to **Returned**. Rescued counts accepted address, payment or reattempt actions. Final delivery is a separate downstream event.

## Exact integration contract

Both public hooks require ENABLE_EVAL=1 and application/json. See [README](README.md#evaluation-api) for request and response shapes. No named external LLM tools were specified in the supplied brief. The transport adapter uses these sandbox names verbatim.

| Method | Route | Payload or query |
|---|---|---|
| GET | /v1/ndr | status=open, page, per_page=50 or awb |
| GET | /v1/shipments/{awb} | Verification in tests/smoke.py |
| GET | /v1/pincodes/{pincode} | Read serviceable before proposing a change |
| POST | /v1/shipments/{awb}/reattempt | date, slot, note |
| POST | /v1/shipments/{awb}/address | line1, landmark, city, pincode |
| POST | /v1/shipments/{awb}/payment-mode | mode=prepaid |
| POST | /v1/shipments/{awb}/rto | reason |
| POST | /v1/shipments/{awb}/opt-out | {} |

## Trade-offs and failure modes

| Decision | Benefit | Cost and next step |
|---|---|---|
| Single process and SQLite | Durable local pilot without infrastructure dependencies | Locks and 30/minute/key limiter are process-local. Multiple replicas need shared locking, rate accounting and transactional jobs. |
| Polling | Recovers open records without depending on dropped webhooks | A changing paginated feed can shift rows. Subsequent scans reconcile open records. Watch lag. |
| Local retrieval and explicit confirmation | No third-party inference, predictable permissions and low marginal cost | Limited slang and negation coverage. Maintain held-out conversations, review errors and hand off hard cases. |
| Synchronous writes with durable retry | Immediate response for healthy TMS and recovery after a lost acknowledgement | Retries can exceed proxy timeouts. Maintenance can stall on a slow tenant. Isolate workers before scaling. |
| Private link and shared operator token | Simple demo access | No individual operator identity or expiring links. Require TLS, an authenticated gateway, tenant isolation and managed secrets for real PII. |
| Web chat and proxy metrics | Easy role-play with visible outcomes | No external delivery receipt or causal savings estimate. Reconcile courier outcomes against a comparison cohort. |


## Operator handoff and reporting

POST /api/ops/{id}/note stores a short operator note in the chat document, separate from events. The customer view excludes notes. Adding a note does not change the conversation revision, create a message or incur messaging cost. The shared browser demo offers role-specific views of fictional data only.

POST /api/ops/{id}/offer requires a current revision, an unblocked conversation in Human state, an allowed language and a permitted action. The server constructs the payload and validates the calendar. The proposal returns the conversation to Active. A customer confirmation triggers the same durable write path used by the assistant. A denial leaves the proposal unsubmitted.

The dashboard computes brand totals within the desk's tenant scope. The CSV contains brand-level counts, recovery percentages and estimated message costs. No conversation IDs, AWBs, messages or notes are included.
