# Dellivery NDR Rescue

Recover failed deliveries through multilingual customer chat, with a live desk for operations. Built for the Dellivery pilot using Python 3.11+ and the standard library. No external model account or frontend build required.

[Discovery and rollout](docs/discovery.md) · [TMS sandbox](https://d2fx6o52qv8n2b.cloudfront.net/)

## Try it

From the repository root run `python server.py` or on Windows `.\start.ps1`. Open http://127.0.0.1:8080. With no TMS key, 15 fictional shipments demonstrate the workflow and simulated metrics. The demo PIN check rejects 999999. Use an unused DB path for a new demo.

1. Select a Waiting shipment and open **Customer chat** in a second tab. The URL fragment is a private access capability. Do not publish it.
2. Try “kal shaam” or “நாளை காலை”. If tomorrow is Sunday, try the day after. Confirm only after checking the displayed date and slot. Watch the event timeline in the desk.
3. On a fresh conversation try “Flat 302, Park Road, near SBI ATM, PIN 56003” followed by “560038”. Confirm the corrected address.
4. Try **Take over**, reply from the desk, then **Resume assistant**. Send STOP from the customer tab to suppress further messages. Test reminders with REMINDER_SECONDS=15 in a fresh database.

## Connect a sandbox

Create a tenant with POST /v1/sandbox/tenants and a JSON name, then set TMS_API_KEY to its api_key using your environment or secret manager. Run `python server.py`. On the prepared Windows machine, `.\start.ps1 -Sandbox -Eval` reads a locally provisioned tenant from the ignored .private directory. Stop the existing server first or use another PORT and DB. No key is included in this repo.

The desk polls 50 open records per page and repeats five minutes after each scan. Ingestion is incremental. A 2,000-record tenant takes at least 40 requests. The browser refreshes every 3.5 seconds. Opening a conversation creates its outbound message in the web channel. No external WhatsApp notification is sent.

| Setting | Default | Meaning |
|---|---|---|
| HOST / PORT | 127.0.0.1 / 8080 | Local bind and port |
| DB | rescue.db | SQLite file, use persistent storage |
| OPS_TOKEN | empty | Desk login token, required outside loopback |
| TMS_API_KEY | empty | Sandbox polling tenant, otherwise demo |
| ENABLE_EVAL | 0 | Set to 1 to expose evaluator routes |
| REMINDER_SECONDS | 1800 | Interval until reminder, then until escalation |
| MESSAGE_INR | 0.35 | Illustrative outbound message cost |

Edit brands.json and restart for greeting prefixes, permitted actions and supported languages. Out-of-policy requests go to the desk. STOP always takes precedence.

## Architecture

```mermaid
flowchart LR
  T[TMS open NDR pages] --> D[SQLite conversations]
  E[Evaluation hooks] --> D
  D <--> A[Local intent and slot handling]
  A <--> C[Customer web chat]
  A --> P[PIN and date checks]
  P --> Q[Confirmation]
  Q --> W[Persistent write queue]
  W --> TMS[Sandbox API]
  W --> D
  D <--> O[Ops desk and takeover]
```

- **agent.py and copy.txt** use character trigram similarity for routing paraphrases, script and keyword detection, deterministic slot extraction and localized templates. The classifier never authorizes a write. Unseen slang, ambiguous negation and complex addresses can require an operator. No LLM prompts or third-party inference.
- **desk.py** deduplicates by tenant and NDR within each channel, serializes each conversation, persists pending actions before HTTP and reuses the same idempotency key after a lost response or restart. Unknown writes stay Writing and retry every minute. Definite validation failures go to review. Local STOP suppression is immediate, including across shipments sharing a phone in the same tenant. One opt-out acknowledgement is returned.
- **tms.py** enforces a rolling 30 requests/minute/key, follows next_page, retries transport errors, 429 and 5xx with backoff and jitter, and honors numeric Retry-After. Run one process and one replica per database. Use separate evaluator and polling tenants.
- **server.py and index.html** provide customer and desk views. The timeline records the initial failure, messages, handoff and write status. Contacted counts outbound chats. Resolved includes accepted returns. Rescued counts accepted redelivery, address or payment actions divided by contacted chats. Cost is outbound messages × MESSAGE_INR / accepted rescues. These are proxy metrics. Confirm final delivery with downstream courier outcomes.

## Evaluation API

Set ENABLE_EVAL=1 and restart. Each evaluator supplies its own sandbox key. The eval scope is isolated from the operator inbox.

```http
POST /api/eval/conversations
Content-Type: application/json

{"awb":"<awb>","tms_api_key":"<sandbox key>"}
```

Returns `{"conversation_id":"…","messages":[{"text":"…"}]}`.

```http
POST /api/eval/conversations/{id}/messages
Content-Type: application/json

{"text":"tomorrow evening"}
```

Returns `{"messages":[{"text":"…"}]}`. Send confirmation in a separate turn. The handler waits for the write and its immediate retries. If retries are exhausted, the durable job remains pending without claiming success. Suppressed replies return an empty list.

## Verification

```sh
python -m unittest -v
python evaluate.py path/to/sample_conversations.jsonl
python smoke.py
```

[Download the official pack](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797841775583-dellivery_pack_v1.1.zip) separately. Keep it outside version control. The local prepared copy is under .private/pilot. The offline harness fixes a Monday IST and mocks serviceability and writes. It scored **300/300** on the supplied examples, including action fields, PIN correction and no-reply escalation. These examples informed the rules. This is regression coverage, not held-out accuracy. The harness does not grade reply quality. The live smoke test provisions a fresh sandbox tenant and writes one reattempt through both HTTP hooks.

## Deployment and limits

Use the Dockerfile with a writable /data volume owned by the rescue user. A Render Blueprint is included for a single paid instance with a 1 GB disk. Review costs before provisioning. Supply TMS_API_KEY, retrieve the generated OPS_TOKEN and use the HTTPS service URL. Check /health and run the evaluator only during the test window. For another host set HOST=0.0.0.0, PORT, OPS_TOKEN and DB on a persistent volume. The included HTTP server is a pilot implementation. Put it behind a TLS reverse proxy with rate limits and request timeouts.

Keep request body logging off. Credentials and transcripts are stored in the local SQLite file for retry and desk access. Use an encrypted, access-restricted volume, delete pilot data after evaluation, and avoid synced folders for real customer information. Before production add managed secret storage, role-based access, expiring chat links, retention controls and monitoring. Human messages have a concession keyword guard and require trained operators. No voice calls, outbound WhatsApp provider, real money collection or verified delivery reporting are included.