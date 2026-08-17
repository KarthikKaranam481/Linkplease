import datetime
from unittest.mock import patch, MagicMock
from app.models.dm_job import DMJob
from app.workers.dm_worker import send_dms_once

@patch("httpx.Client.post")
def test_transient_500_retry_policy(mock_post, client, db):
    """
    Tests that a transient server error (HTTP 500) causes the sender worker
    to increment attempt count and schedule a retry. After MAX_SEND_RETRIES,
    it should mark the job as permanently failed.
    """
    # 1. Create a job manually in the database
    job = DMJob(
        rule_id="r1",
        recipient_user_id="usr_1",
        comment_id="cmt_1",
        status="queued",
        dm_message="test message",
        idempotency_key="r1:usr_1",
        attempts=0,
        next_attempt_at=datetime.datetime.utcnow() - datetime.timedelta(seconds=1)
    )
    db.add(job)
    db.commit()

    # 2. Mock 500 error response
    mock_post.return_value = MagicMock(status_code=500, text="Internal server error")

    # Run sender (Attempt 1)
    send_dms_once(db)
    db.refresh(job)
    assert job.status == "queued"
    assert job.attempts == 1
    assert job.dm_id is None
    assert job.next_attempt_at > datetime.datetime.utcnow()

    # Reset next_attempt_at to past to trigger Attempt 2
    job.next_attempt_at = datetime.datetime.utcnow() - datetime.timedelta(seconds=1)
    db.commit()

    # Run sender (Attempt 2)
    send_dms_once(db)
    db.refresh(job)
    assert job.status == "queued"
    assert job.attempts == 2

    # Reset next_attempt_at to past to trigger Attempt 3 (MAX_SEND_RETRIES is 3 in tests)
    job.next_attempt_at = datetime.datetime.utcnow() - datetime.timedelta(seconds=1)
    db.commit()

    # Run sender (Attempt 3)
    send_dms_once(db)
    db.refresh(job)
    # Since MAX_SEND_RETRIES = 3, this third attempt should fail the job
    assert job.status == "failed"
    assert job.attempts == 3

@patch("httpx.Client.post")
def test_permanent_400_failure(mock_post, client, db):
    """
    Tests that a permanent client error (HTTP 400) causes the job
    to fail immediately without retrying.
    """
    job = DMJob(
        rule_id="r2",
        recipient_user_id="usr_2",
        comment_id="cmt_2",
        status="queued",
        dm_message="test message",
        idempotency_key="r2:usr_2",
        attempts=0,
        next_attempt_at=datetime.datetime.utcnow() - datetime.timedelta(seconds=1)
    )
    db.add(job)
    db.commit()

    # Mock 400 error response
    mock_post.return_value = MagicMock(status_code=400, text="Bad Request: user not found")

    send_dms_once(db)
    db.refresh(job)

    # Should fail immediately
    assert job.status == "failed"
    assert job.attempts == 1
