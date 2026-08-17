# LinkPlease — Reliable Event-Driven Auto-DM Backend

LinkPlease is a production-quality, reliable, event-driven backend built to automate comment-to-DM flows for creators. When a comment matches a creator-defined keyword (e.g. `PRICE`), the system automatically sends a configured message to the commenter via the PseudoGram API.

The system is architected to survive duplicate webhooks, out-of-order events, process restarts, high event volume, concurrency races, API rate limits, transient HTTP 500 errors, and network cuts.

---

## 1. Architecture Flow

```text
PseudoGram Gateway
    │
    │ 1. POST /webhook (HMAC Signature Verified)
    ▼
FastAPI Application
    │
    │ 2. Insert Event (Atomic Event Idempotency Check)
    ▼
PostgreSQL Database (Transactional Outbox & State Store)
    │
    │ 3. Background Thread Polling (FOR UPDATE SKIP LOCKED)
    ▼
DM Worker Loops
    ├── Event Processor: Parses comments, matches rules, enqueues DM jobs.
    ├── DM Sender: Handles rate limits, sends DMs via POST /v1/dm/send (Idempotency Key).
    └── Reconciliation: Periodically polls status via GET /v1/dm/{dm_id}.
    │
    │ 4. Call External Gateway
    ▼
PseudoGram External API
```

---

## 2. Why These Technologies?

1. **Python 3.11 + FastAPI**: FastAPI provides a high-performance, asynchronous web server, type-safety with Pydantic, and self-documenting endpoints.
2. **PostgreSQL**: Postgres is the single source of truth. Storing the queue state and application state in the same database enables the **Transactional Outbox Pattern**. This prevents standard distributed systems bugs (e.g. queue message processed but database transaction rolls back).
3. **Database-Backed Job Queue**: Rather than bringing in heavy dependencies like RabbitMQ, Celery, or Kafka, the system implements a robust queue using the `dm_jobs` table and `SELECT ... FOR UPDATE SKIP LOCKED` query pattern. This supports concurrent workers, ensures zero message loss across restarts, and maintains simplicity.
4. **StaticPool SQLite (Local/Test)**: In-memory SQLite is used during tests. The connection pool is configured to use `StaticPool` to share the in-memory connection across worker threads, preventing `no such table` errors.

---

## 3. Design Decisions & Invariants

### Event Idempotency (Webhook Ingestion)
Every webhook event contains a unique `event_id`. The database `webhook_events` table enforces a `UNIQUE` constraint on the `event_id` column. If an event is received twice, the insert fails, the transaction rolls back, and we return HTTP 200 immediately to the publisher without duplicating work.

### DM Idempotency (One DM Per User Per Rule)
The system guarantees that a user receives at most one DM for a given rule. This is enforced at the database level by a `UNIQUE` constraint on `idempotency_key`, which is deterministically generated as `rule_id:recipient_user_id`. When creating DM jobs, we use a database `SAVEPOINT` (`db.begin_nested()`). If a duplicate job is inserted, the constraint violation is caught, a record is added to `duplicates_blocked` for stats, and the main transaction commits successfully.

### Race Condition & Concurrency Protection
If two matching events for the same user arrive simultaneously, concurrent workers attempting to process them will race to insert the `DMJob`. The database's `UNIQUE(idempotency_key)` constraint ensures only one insert succeeds. The loser thread rolls back its savepoint and increments `duplicates_blocked`.

### API Rate Limiting & 429 Retry-After
The PseudoGram API allows 10 requests per rolling 60 seconds. A central database-locked table (`rate_limiter`) tracks the request sliding-window. Before calling the API, a worker must acquire a slot. If the limit is reached or the API responds with a `429 Rate Limited` containing a `Retry-After` header:
1. The global `block_until` timestamp is set in the database.
2. All workers defer active sending or reconciliation tasks until the block window expires, preventing rate-limit violations.

### Delivery Reconciliation
The DM send API returns HTTP 202 (Accepted) immediately, which does not mean delivered. The job remains in the queue with a populated `dm_id`. The reconciliation worker polls `GET /v1/dm/{dm_id}`:
* If `delivered`: Status transitions to `sent` (this is when it is counted under `sent` statistics).
* If `failed`: If attempts < `MAX_SEND_RETRIES`, we reset `dm_id = None` so the sender worker retries sending it using the stable idempotency key. Otherwise, status transitions to `failed`.
* If `queued`: Do nothing and check again later.

### Out-of-Order Comment Deletion
Webhooks can arrive out of order (e.g. `comment.deleted` before `comment.created`). We handle this via comment status upserts:
* If a comment deletion arrives early, we insert the comment record directly in `'deleted'` status.
* When the created webhook arrives later, it attempts to insert/update the comment. It sees that the comment status is already `'deleted'`, so it skips rule matching and never schedules a DM.
* If the comment is already queued when the deletion arrives, we immediately update the job status to `'cancelled'`.

---

## 4. API Endpoints

### `POST /webhook`
Receives comment webhooks. Returns HTTP 200.
* Validates signature using `HMAC-SHA256(raw_body, API_KEY)` matching the `X-PseudoGram-Signature` header.

### `POST /rules`
Creates keyword rules. Returns HTTP 201.
```json
{
  "keyword": "PRICE",
  "dm_message": "Here is the price list: https://example.com/prices"
}
```

### `GET /stats`
Returns persistent, accurate statistics.
```json
{
  "sent": 142,
  "failed": 3,
  "queued": 8,
  "duplicates_blocked": 57
}
```

### `GET /health`
Verifies service availability.

---

## 5. Local Setup

### Environment Variables
Create a `.env` file in the root directory (based on `.env.example`):
```text
DATABASE_URL=sqlite:///./linkplease.db
PSEUDOGRAM_API_KEY=your_key_here
PSEUDOGRAM_BASE_URL=https://pseudogram-api.onrender.com
MAX_SEND_RETRIES=5
BACKOFF_FACTOR=2.0
RATE_LIMIT=10
RATE_WINDOW_SECONDS=60
VERIFY_SIGNATURES=true
```

### Running Locally with Uvicorn
1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Start the application:
   ```bash
   uvicorn app.main:app --reload --port 8000
   ```

### Running Locally with Docker Compose
To run the full stack (FastAPI app + PostgreSQL database) locally:
```bash
docker-compose up --build
```

---

## 6. Running Tests

To execute the unit and integration test suite (runs synchronously using in-memory SQLite):
```bash
python -m pytest -v
```

---

## 7. Running Load Tests

To trigger the simulator load test (pushes 500 events over 10 seconds to the endpoint):
1. Start your local server (make sure it's exposed, e.g. using `ngrok` if testing against the public render API, or run it on a deployed server).
2. Run the load test script:
   ```bash
   python scripts/load_test.py <YOUR_SERVICE_URL> [count] [duration]
   ```
   Example:
   ```bash
   python scripts/load_test.py https://my-deployed-linkplease.render.com 500 10
   ```

---

## 8. Failure Modes & Mitigations

See [FAILURES.md](FAILURES.md) for a detailed analysis of failure scenarios, edge cases, and crash recovery details.
