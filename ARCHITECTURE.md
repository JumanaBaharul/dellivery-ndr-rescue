# Rescue architecture

One Python process serves the desk, customer channel and evaluation API. It owns the TMS request budget and background workers. The transaction boundary is SQLite or a PostgreSQL session. Local files on Render Free are ephemeral. Run server.py from the repository root. The rescue package resolves config/ and frontend/ from its own location. Local .env and relative DB paths use the working directory.

## Request and event flow

```mermaid
flowchart LR
  T[TMS open NDR pages] -->|poll| P[desk.poll]
  P --> C[desk.create]
  E[POST /api/eval/conversations] -->|GET ndr by AWB with supplied key| C
  C --> D[(SQLite or PostgreSQL)]
  W[Web chat] --> H[rescue.api.Handler]
  M[POST messages] --> H
  O[Operations console] <-->|sample cookie or polling operator token| H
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

| Table | Columns | Purpose |
|---|---|---|
| settings | id integer primary key, salt | Persistent random material for stable HMAC identifiers. Keep it with the database on restore. |
| chats | id text primary key, scope, state, body | One JSON document per scoped NDR. The queue index covers scope and state. |
| overview | id, scope, last_event, updated, body | Encrypted server summaries for paginated inbox reads and metrics. |
| blocked | contact text primary key | Contact suppression across shipments for the same tenant key. Uses the AWB if phone is missing. |

The chat ID is a truncated HMAC over scope, tenant credential and NDR ID. Scope identifies a visitor sample, private demo, polling tenant or evaluator channel. The JSON body contains the shipment summary, contact digest, evaluator credential when needed, language, timestamps, pending proposal, partially collected fields, job, outcome and ordered events. Each event holds role, text and Unix time. The database contains sensitive chat text and sandbox credentials. Restrict file access, encrypt the underlying disk and exclude backups from Git. Never log the chat URL fragment or request body.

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
| Single process and transactional store | SQLite for local use or optional externally hosted PostgreSQL | Locks and 30/minute/key limiter are process-local. Multiple replicas need shared locking, rate accounting and transactional jobs. |
| Polling | Recovers open records without depending on dropped webhooks | A changing paginated feed can shift rows. Subsequent scans reconcile open records. Watch lag. |
| Local retrieval and explicit confirmation | No third-party inference, predictable permissions and low marginal cost | Limited slang and negation coverage. Maintain held-out conversations, review errors and hand off hard cases. |
| Synchronous writes with durable retry | Immediate response for healthy TMS and recovery after a lost acknowledgement | Retries can exceed proxy timeouts. Maintenance can stall on a slow tenant. Isolate workers before scaling. |
| Private link and shared operator token | Simple demo access | Operators share a token. Customer links expire after 24 hours and can be forwarded. Require TLS, an authenticated gateway, tenant isolation and managed secrets for real PII. |
| Web chat and proxy metrics | Easy role-play with visible outcomes | No external delivery receipt or causal savings estimate. Reconcile courier outcomes against a comparison cohort. |


## Operator handoff and reporting

POST /api/ops/{id}/note stores a short operator note in the chat document, separate from events. The customer view excludes notes. Adding a note does not change the conversation revision, create a message or incur messaging cost. The shared browser demo offers role-specific views of fictional data only.

POST /api/ops/{id}/offer requires a current revision, an unblocked conversation in Human state, an allowed language and a permitted action. The server constructs the payload and validates the calendar. The proposal returns the conversation to Active. A customer confirmation triggers the same durable write path used by the assistant. A denial leaves the proposal unsubmitted.

The dashboard computes brand totals within the desk's tenant scope. The CSV contains brand-level counts, recovery percentages and estimated message costs. No conversation IDs, AWBs, messages or notes are included.


## Access and lifecycle

Public samples use an HttpOnly, SameSite=Strict cookie. A reset clears that sample scope. The Pages version runs in the browser. Polling requires X-Ops-Token for desk access and a separate signed X-Chat-Token for customer access. A customer turn must reference the current revision except for STOP. Operators can propose changes but cannot use the desk messages endpoint to confirm them. The evaluator has a separate scope and retains its required API contract.

The Python service uses Fernet for chat and summary bodies. The polling key comes from the environment. Cleanup targets samples after one day of inactivity, evaluator conversations after seven days and closed polling records after 30 days. Pending writes are excluded. Suppression digests persist. These intervals do not erase backups.

The HTTP server caps concurrent handlers at 24. Request budgets use the direct peer address and a process-wide ceiling. Clients behind a shared proxy may share a budget. The inbox pages through 100 records per request. Dashboard totals still require a scope scan on cache misses. Incident logs omit payloads and exception messages. Health counters reset on restart.


## Optional PostgreSQL storage

Setting DATABASE_URL switches the server to a bounded pool of six connections. Bootstrap in rescue/postgres.py locks and versions schema rescue_private, outside the default public API schema. The settings row adds a version number. Encrypted bodies use bytea. Chat, summary and any suppression insert commit together. Connections roll back unfinished transactions on return. A stable DATA_KEY and settings salt are necessary across restarts. Existing SQLite rows are deliberately excluded from a new installation. Keep the same database and key through future releases.

A write first commits its job and idempotency key. A timeout leaves Writing for retry. A second transaction saves acceptance. The network operation is outside the database transaction. One active worker process is assumed and overlapping deployments may retry the same job. Sandbox idempotency is still necessary. Render sleep delays all scheduled work. See [deployment checks](docs/release.md).

For PostgreSQL guest sessions, the app stages fictional walkthrough rows in request-local memory. A transaction takes a per-scope advisory lock and inserts all 15 encrypted samples and their summaries as a batch. Existing sessions are preserved.
