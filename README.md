# Dellivery NDR Rescue

[Deploy this free Render blueprint](https://render.com/deploy?repo=https://github.com/JumanaBaharul/dellivery-ndr-rescue/tree/render-free)

This branch deploys one free web service. Each visitor gets a separate fictional inbox. Use the service root URL for review and submit sandbox credentials only through the evaluator API. No paid disk, account-wide TMS key or operator login is needed for this configuration.

Recover failed deliveries through multilingual customer chat, with a live desk for operations. Built for the Dellivery pilot using Python 3.11+ and the standard library. No external model account or frontend build required.

[Architecture and data model](ARCHITECTURE.md) · [Configuration template](.env.example) · [Discovery and rollout](docs/discovery.md) · [TMS sandbox](https://d2fx6o52qv8n2b.cloudfront.net/)

## [Open the interactive demo](https://jumanabaharul.github.io/dellivery-ndr-rescue/)

No login required. Allow a few seconds for the Python runtime to load. Select a waiting shipment, open **Customer chat** in the same browser and choose a delivery slot. Confirm it and return to the inbox. Try **Take over** on another shipment. **Reset demo** restores the sample data.

GitHub Pages runs the Python agent and SQLite locally in your browser via Pyodide. Only use fictional details. Other browser profiles cannot see your sample chats. The demo uses simulated TMS responses and processes reminders while open. For the server-side evaluation hooks, use the Python deployment described below.

### What to try in the inbox

- **Oldest open** sorts unresolved shipments by time since outreach. The age turns red after two hours as a review cue. The pilot target is a median across shipments.
- In **Customer chat**, pick a day and a slot. Dates follow India time and skip Sundays. The customer still has to confirm before the request goes through.
- Check the booked date and slot on the customer receipt and in Shipment details. An uncertain write stays pending until acceptance. A stale browser confirmation is rejected if the conversation has changed.

### Operator walkthrough

1. Choose **Escalations** or select an open conversation and choose **Take over**.
2. Open **Private notes** to save a handoff for the next operator. Notes stay out of customer messages and exports. Do not enter sensitive information. In the browser demo, both roles share local storage and use fictional data.
3. Select **Propose action** to request a new delivery slot, a prepaid switch or a return. The available choices respect brand policies. The assistant resumes and waits for the customer to confirm. The desk cannot confirm for them.
4. In **Analytics**, select a brand to see its shipments or use **Export CSV** for aggregate counts and costs. The report orders brands by cases open at least two hours, then total open cases. A dash means there is no denominator. Costs include outbound messaging only.

## Project layout

| Path | Responsibility |
|---|---|
| `server.py`, `start.ps1` | Python entry point and optional Windows launcher |
| rescue/ | HTTP routes, conversation logic, persistence and TMS client |
| frontend/ | Shared desk and chat HTML, CSS and browser JavaScript |
| config/ | Brand rules and localized messages |
| tests/ | Unit tests, conversation replay and opt-in TMS smoke test |
| docs/ | Pilot discovery note |
| ARCHITECTURE.md | System design, data model and trade-offs |
| .private/ | Optional local runtime and pilot fixtures, excluded from Git |

## Setup

Use Python 3.11 or newer. No pip packages, Node installation or paid AI account are required.

```powershell
git clone https://github.com/JumanaBaharul/dellivery-ndr-rescue.git
Set-Location dellivery-ndr-rescue
Copy-Item .env.example .env
python server.py
```

On macOS or Linux run `python3 server.py` in the clone. The Python entry point reads .env as plain KEY=value lines, with existing environment variables taking precedence. Use unquoted values. The Docker build excludes .env. Supply secrets via the host environment. Never commit .env or the pilot pack. Use an encrypted local folder for DB when connecting a real sandbox key.

## Test logins and review access

| Surface | Access |
|---|---|
| Local demo | Open http://127.0.0.1:8080 in a fresh window. Default loopback demo requires no username or password. |
| Hosted operations desk | Enter the deployment's OPS_TOKEN in the prompt. Provide reviewers a temporary token through a private channel. No shared credential is in this repository. |
| Customer chat | Select a shipment and click Customer chat. Anyone with that link can reply. No account required. |
| Automated evaluator | Enable ENABLE_EVAL=1 on the deployment. Supply the evaluator tenant key in the start request. No ops login required. |

**Reviewer access**. The public browser demo and the server evaluation URL serve different purposes. GitHub Pages cannot accept evaluator POST requests. Use the Render service root for evaluation, not the Pages URL.

## Feature status

| Area | Status | Review evidence |
|---|---|---|
| M1 Discovery | Complete | docs/discovery.md |
| M2 Transport | Implemented | Pagination, rolling limit, retry and lost-response tests |
| M3 Agent | Implemented for pilot | Four language modes, structured confirmation, reminder and handoff |
| M4 Write-back | Sandbox tested | Reattempt, address, prepaid link, return and opt-out |
| M5 Ops | Implemented | Inbox, escalation queue, analytics filters, timeline and takeover |
| M6 Safety | Pilot safeguards | Local processing, log suppression, STOP and concession guards. Human free text needs oversight. |
| G1 Evaluation and cost | Implemented | Replay harness and estimated outbound cost per accepted rescue |
| G2 Brand controls | Partial | Prefix, language and action allowlists. No general tone rewriting. |
| Bonus | Partial | PIN serviceability, native Hindi and Tamil. No outbound voice. |
| Hosting | Browser demo | GitHub Pages for interactive review. The Render blueprint enables the Python evaluation API. |

## AI usage log

| Workstream | AI assistance | Validation and limits |
|---|---|---|
| Discovery and design | OpenAI Codex read the brief, transcript and sample data, proposed workflows and drafted the discovery note. | Dataset counts and constraints checked against the supplied pack. No real customer interviews. |
| Implementation | Codex authored the Python service, agent rules, localized copy, UI, SVG illustration, deployment files and tests. | Local browser checks, replay and sandbox writes. Native-language quality still needs human review. |
| Debugging and release | Codex tested duplicate confirmations, mobile layout and takeover, adjusted the UI and audited Git history. | See verification commands below. Passing the supplied examples does not predict hidden-case accuracy. |
| Runtime | Local character trigrams, rules and templates. No external generative model calls. | Customer messages stay in the application and relevant fields are sent to the TMS. The database stores sensitive data. |

## Try it

From the repository root run `python server.py` or on Windows `.\start.ps1`. Open http://127.0.0.1:8080. With no TMS key, 15 fictional shipments demonstrate the workflow and simulated metrics. The demo PIN check rejects 999999. Use an unused DB path for a new demo.

1. Select a Waiting shipment and open **Customer chat** in a second tab. The URL fragment is a private access capability. Do not publish it.
2. Try “kal shaam” or “நாளை காலை”. If tomorrow is Sunday, try the day after. Confirm only after checking the displayed date and slot. Watch the event timeline in the desk.
3. On a fresh conversation try “Flat 302, Park Road, near SBI ATM, PIN 56003” followed by “560038”. Confirm the corrected address.
4. Try **Take over**, reply from the desk, then **Resume assistant**. Send STOP from the customer tab to suppress further messages. Test reminders with REMINDER_SECONDS=15 in a fresh database.

## Connect a sandbox

Create a tenant with POST /v1/sandbox/tenants and a JSON name, then set TMS_API_KEY to its api_key using your environment or secret manager. Run `python server.py`. Alternatively run `python server.py --sandbox --eval`. On the prepared Windows machine, `.\start.ps1 -Sandbox -Eval` reads a locally provisioned tenant from the ignored .private directory. Stop the existing server first or use another PORT and DB. No key is included in this repo.

The desk polls 50 open records per page and repeats five minutes after each scan. Ingestion is incremental. A 2,000-record tenant takes at least 40 requests. The browser refreshes every 3.5 seconds. Opening a conversation creates its outbound message in the web channel. No external WhatsApp notification is sent.

| Setting | Default | Meaning |
|---|---|---|
| HOST / PORT | 127.0.0.1 / 8080 | Local bind and port |
| DB | rescue.db | SQLite file, use persistent storage |
| OPS_TOKEN | empty | Desk login token, required outside loopback except in isolated public demo mode |
| TMS_API_KEY | empty | Sandbox polling tenant, otherwise demo |
| ENABLE_EVAL | 0 | Set to 1 to expose evaluator routes |
| REMINDER_SECONDS | 1800 | Interval until reminder, then until escalation |
| MESSAGE_INR | 0.35 | Illustrative outbound message cost |

Edit config/brands.json and restart for greeting prefixes, permitted actions and supported languages. Out-of-policy requests go to the desk. STOP always takes precedence.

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

- **rescue/agent.py and config/copy.txt** use character trigram similarity for routing paraphrases, script and keyword detection, deterministic slot extraction and localized templates. The classifier never authorizes a write. Unseen slang, ambiguous negation and complex addresses can require an operator. No LLM prompts or third-party inference.
- **rescue/desk.py** deduplicates by tenant and NDR within each channel, serializes each conversation, persists pending actions before HTTP and reuses the same idempotency key after a lost response or restart. Unknown writes stay Writing and retry every minute. Definite validation failures go to review. Local STOP suppression is immediate, including across shipments sharing a phone in the same tenant. One opt-out acknowledgement is returned.
- **rescue/tms.py** enforces a rolling 30 requests/minute/key, follows next_page, retries transport errors, 429 and 5xx with backoff and jitter, and honors numeric Retry-After. Run one process and one replica per database. Use separate evaluator and polling tenants.
- **rescue/api.py and frontend/** provide customer and desk views. The timeline records the initial failure, messages, handoff and write status. Contacted counts outbound chats. Resolved includes accepted returns. Rescued counts accepted redelivery, address or payment actions divided by contacted chats. Cost is outbound messages × MESSAGE_INR / accepted rescues. These are proxy metrics. Confirm final delivery with downstream courier outcomes.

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
python -m tests.evaluate path/to/sample_conversations.jsonl
python -m tests.smoke
```

[Download the official pack](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797841775583-dellivery_pack_v1.1.zip) separately. Keep it outside version control. The local prepared copy is under .private/pilot. The offline harness fixes a Monday IST and mocks serviceability and writes. It scored **300/300** on the supplied examples, including action fields, PIN correction and no-reply escalation. These examples informed the rules. This is regression coverage, not held-out accuracy. The harness does not grade reply quality. The live smoke test provisions a fresh sandbox tenant and writes one reattempt through both HTTP hooks.

## Browser demo build

Use Python 3.12 and run `python tools/build_demo.py`, then `python -m http.server 9000 --directory build/pages`. Visit http://localhost:9000. Run python tests/check_pages.py with Chrome installed to verify the inbox, cross-tab rescheduling and human takeover. The build downloads pinned Pyodide 0.27.7 and checks SHA-256 hashes. Only the listed Python modules, translations, brand settings, runtime and web assets are bundled. The Pages workflow runs offline tests on main before publishing. Changes to server secrets and local databases are excluded.

## Deployment and limits

The free Render service uses /tmp/rescue.db. It can sleep after 15 minutes of inactivity, and its database is lost on sleep, restart or redeploy. The first request after sleep can be slow. PUBLIC_DEMO=1 is only honored without TMS_API_KEY. The server requires OPS_TOKEN if a real polling tenant is configured. The demo inbox is separate from evaluator shipments. The included HTTP server is a pilot implementation. Put it behind a TLS reverse proxy with rate limits and request timeouts.

Keep request body logging off. Credentials and transcripts are stored in the local SQLite file for retry and desk access. Use an encrypted, access-restricted volume, delete pilot data after evaluation, and avoid synced folders for real customer information. Before production add managed secret storage, role-based access, expiring chat links, retention controls and monitoring. Human messages have a concession keyword guard and require trained operators. No voice calls, outbound WhatsApp provider, real money collection or verified delivery reporting are included.
