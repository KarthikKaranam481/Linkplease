import datetime
from app.models.dm_job import DMJob

def test_list_jobs_and_retry_failed(client, db):
    """Tests the /jobs list and /jobs/retry-failed endpoints."""
    # 1. Verify initial list is empty
    res = client.get("/jobs")
    assert res.status_code == 200
    assert len(res.json()) == 0

    # 2. Add some jobs
    db.add(DMJob(rule_id="r1", recipient_user_id="usr_a", comment_id="c1", status="sent", dm_message="msg1", idempotency_key="r1:usr_a"))
    db.add(DMJob(rule_id="r1", recipient_user_id="usr_b", comment_id="c2", status="failed", dm_message="msg2", idempotency_key="r1:usr_b", attempts=3, error_message="Fatal Outage"))
    db.add(DMJob(rule_id="r1", recipient_user_id="usr_c", comment_id="c3", status="queued", dm_message="msg3", idempotency_key="r1:usr_c"))
    db.commit()

    # 3. List jobs without filter
    res = client.get("/jobs")
    assert res.status_code == 200
    assert len(res.json()) == 3

    # 4. List jobs with status=failed filter
    res = client.get("/jobs?status=failed")
    assert res.status_code == 200
    jobs = res.json()
    assert len(jobs) == 1
    assert jobs[0]["recipient_user_id"] == "usr_b"
    assert jobs[0]["status"] == "failed"
    assert jobs[0]["error_message"] == "Fatal Outage"

    # 5. Bulk retry failed jobs
    retry_res = client.post("/jobs/retry-failed")
    assert retry_res.status_code == 200
    assert retry_res.json() == {"status": "ok", "retried_count": 1}

    # 6. Verify job status updated in DB
    db.expire_all()
    failed_job = db.query(DMJob).filter(DMJob.recipient_user_id == "usr_b").first()
    assert failed_job.status == "queued"
    assert failed_job.attempts == 0
    assert failed_job.error_message is None
    assert failed_job.dm_id is None
