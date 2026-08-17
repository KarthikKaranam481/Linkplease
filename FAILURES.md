# LinkPlease Failure Analysis

This document describes concrete failure scenarios that can still occur in the system, explaining their technical impact and how the current architecture mitigates or recovers from them.

---

## 1. Network Disruption After API Acceptance But Before Client Response

### Scenario
The background `DMSenderWorker` calls `POST /v1/dm/send` to deliver a message. The PseudoGram API receives the request, queues the DM, and returns HTTP 202. However, due to a network disruption (e.g., intermediate router failure, connection reset), the worker does not receive the response and raises a `httpx.RequestError`.

### Impact
In the database, the job status remains `queued` and `dm_id` remains `NULL`. The worker treats this network failure as transient, schedules a retry, and increments the attempts count.

### Mitigation
When the worker retries the job, it calls the API with the **exact same deterministic `Idempotency-Key`** (`rule_id:recipient_user_id`). The PseudoGram API recognizes this key, returns the existing `dm_id` and state, and avoids sending a duplicate message to the commenter.

---

## 2. Process Crash After API Success But Before Database Commit

### Scenario
The worker makes the API call, receives HTTP 202, and parses the `dm_id`. Before it can execute `db.commit()` to save the `dm_id` in the database, the host process crashes (e.g., due to an Out-Of-Memory error, hardware failure, or container restart).

### Impact
Upon recovery and restart, the database state shows the job as `status = 'queued'` and `dm_id = NULL`.

### Mitigation
Since the database transaction was never committed, the job is picked up by the sender worker loop again. When it retries the API call, it uses the same deterministic `Idempotency-Key` (`rule_id:recipient_user_id`). The PseudoGram API sees the duplicate request, rejects sending a new message, and returns the original `dm_id`. The worker receives this, commits it successfully, and continues. No duplicate DM is sent.

---

## 3. Database Inaccessibility During Webhook Ingestion

### Scenario
A burst of webhooks arrives, but the PostgreSQL database is temporarily unreachable, locked, or overloaded.

### Impact
The FastAPI webhook endpoint fails to write the raw webhook event into the `webhook_events` table and responds with an HTTP 500 error or timeouts.

### Mitigation
Because `/webhook` fails to return HTTP 200, the external webhook publisher (PseudoGram) treats the delivery as failed and queues the webhook event for retry. Once the database recovers, the retried webhook is successfully written and subsequently processed. This relies on the publisher's retry guarantees, ensuring no events are silently dropped.

---

## 4. Persistent API Outage Beyond Max Retries

### Scenario
The PseudoGram API is down or returning HTTP 500 continuously for hours. A queued job is retried but continually fails, eventually exhausting all `MAX_SEND_RETRIES` (e.g., 5 attempts).

### Impact
The job status is set to `'failed'` permanently and counted in the `/stats` failed count.

### Mitigation & Recovery
The system provides observability by capturing the recipient, rule, comment, attempt count, last error message, and timestamps in the `dm_jobs` table. System administrators can monitor the table for failed jobs. Once the API is restored, administrators can manually run a script or sql query to reset these jobs:
```sql
UPDATE dm_jobs
SET status = 'queued', attempts = 0, dm_id = NULL, next_attempt_at = NOW()
WHERE status = 'failed' AND error_message LIKE '%Transient%';
```
This moves them back into the active sending queue.

---

## 5. Early Deletion Event Arriving During Webhook Processing Race

### Scenario
A user posts a comment and immediately deletes it within milliseconds. Two webhooks are fired: `comment.created` and `comment.deleted`. Because of network routing, the `comment.deleted` webhook arrives slightly after the `comment.created` webhook, but they are processed in parallel by concurrent worker threads.
* Thread A processes `comment.created`.
* Thread B processes `comment.deleted`.
Thread B reads the comment status, updates it to `'deleted'` in the DB, and attempts to cancel the queued `dm_job`. Simultaneously, Thread A matches rules and attempts to insert the `dm_job`.

### Impact
There is a race condition where Thread A might write the `dm_job` *after* Thread B has already finished updating comments and cancelling existing jobs, resulting in a DM being sent for a deleted comment.

### Mitigation
To mitigate this, both threads wrap their operations in transactions and use `SELECT ... FOR UPDATE` locks where appropriate. Additionally:
* When Thread A inserts a comment, it does so using an upsert. If it sees that Thread B has already written the comment as `'deleted'`, Thread A skips rule matching and job creation entirely.
* If Thread A inserts the job first, when Thread B runs, it executes:
  ```sql
  UPDATE dm_jobs SET status = 'cancelled' WHERE comment_id = :comment_id AND dm_id IS NULL;
  ```
  Since Thread A committed the job first, Thread B's update successfully cancels it before it can be sent by the sender worker.
