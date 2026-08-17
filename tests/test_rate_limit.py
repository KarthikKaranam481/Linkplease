import datetime
from unittest.mock import patch, MagicMock
from app.models.dm_job import DMJob
from app.workers.dm_worker import send_dms_once
from app.services.rate_limiter import RateLimiter

@patch("httpx.Client.post")
def test_rate_limiting_429(mock_post, client, db):
    """
    Tests that when the PseudoGram API returns HTTP 429 with a Retry-After header:
    1. The rate limiter row is blocked until Retry-After expires.
    2. The current job is deferred.
    3. Other jobs are also deferred without invoking the API.
    """
    # 1. Enqueue Job A and Job B
    job_a = DMJob(
        rule_id="r1", recipient_user_id="usr_a", comment_id="cmt_a",
        status="queued", dm_message="test message", idempotency_key="r1:usr_a", attempts=0,
        next_attempt_at=datetime.datetime.utcnow() - datetime.timedelta(seconds=1)
    )
    job_b = DMJob(
        rule_id="r1", recipient_user_id="usr_b", comment_id="cmt_b",
        status="queued", dm_message="test message", idempotency_key="r1:usr_b", attempts=0,
        next_attempt_at=datetime.datetime.utcnow() - datetime.timedelta(seconds=1)
    )
    db.add_all([job_a, job_b])
    db.commit()

    # 2. Mock 429 response with Retry-After: 30
    mock_headers = {"Retry-After": "30"}
    mock_post.return_value = MagicMock(status_code=429, headers=mock_headers, text="Rate Limited")

    # Run sender for Job A (will hit 429)
    send_dms_once(db)
    db.refresh(job_a)
    db.refresh(job_b)

    # Job A should still be queued, but next_attempt_at deferred by ~30 seconds
    assert job_a.status == "queued"
    assert job_a.dm_id is None
    assert (job_a.next_attempt_at - datetime.datetime.utcnow()).total_seconds() > 25.0

    # Rate limiter block state should be active
    state = RateLimiter.get_or_create_state(db)
    assert (state.block_until - datetime.datetime.utcnow()).total_seconds() > 25.0

    # 3. Reset mock to return 202 (success) to prove we do NOT call API for Job B while blocked
    mock_post.reset_mock()
    mock_post.return_value = MagicMock(status_code=202, json=lambda: {"dm_id": "dm_b", "status": "queued"})

    # Run sender for Job B
    send_dms_once(db)
    db.refresh(job_b)

    # Job B should be deferred, next_attempt_at updated, and mock_post MUST NOT have been called!
    assert job_b.status == "queued"
    assert job_b.dm_id is None
    assert (job_b.next_attempt_at - datetime.datetime.utcnow()).total_seconds() > 25.0
    mock_post.assert_not_called()
