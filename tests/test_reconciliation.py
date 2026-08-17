import datetime
from unittest.mock import patch, MagicMock
from app.models.dm_job import DMJob
from app.workers.dm_worker import reconcile_dms_once

@patch("httpx.Client.get")
def test_reconciliation_delivered(mock_get, client, db):
    """Tests that a 'delivered' response from PseudoGram updates status to 'sent'."""
    job = DMJob(
        rule_id="r1", recipient_user_id="usr_1", comment_id="cmt_1",
        status="queued", dm_message="test message", dm_id="dm_deliv_1", idempotency_key="r1:usr_1",
        attempts=1, next_attempt_at=datetime.datetime.utcnow() - datetime.timedelta(seconds=1)
    )
    db.add(job)
    db.commit()

    mock_get.return_value = MagicMock(status_code=200, json=lambda: {"dm_id": "dm_deliv_1", "status": "delivered"})

    reconcile_dms_once(db)
    db.refresh(job)

    assert job.status == "sent"

@patch("httpx.Client.get")
def test_reconciliation_failed_under_max_retries(mock_get, client, db):
    """
    Tests that a 'failed' status during reconciliation triggers a retry
    by resetting dm_id to None and scheduling a retry if attempts < Max Retries.
    """
    job = DMJob(
        rule_id="r1", recipient_user_id="usr_1", comment_id="cmt_1",
        status="queued", dm_message="test message", dm_id="dm_fail_1", idempotency_key="r1:usr_1",
        attempts=1, next_attempt_at=datetime.datetime.utcnow() - datetime.timedelta(seconds=1)
    )
    db.add(job)
    db.commit()

    mock_get.return_value = MagicMock(status_code=200, json=lambda: {"dm_id": "dm_fail_1", "status": "failed"})

    reconcile_dms_once(db)
    db.refresh(job)

    # Status remains queued, but dm_id reset to None so sender worker retries it
    assert job.status == "queued"
    assert job.dm_id is None
    assert job.next_attempt_at > datetime.datetime.utcnow()
    # Attempts not incremented during reconciliation check; it will increment when sent again
    assert job.attempts == 1

@patch("httpx.Client.get")
def test_reconciliation_failed_at_max_retries(mock_get, client, db):
    """
    Tests that a 'failed' status during reconciliation sets status to 'failed'
    if attempts >= Max Retries.
    """
    job = DMJob(
        rule_id="r1", recipient_user_id="usr_1", comment_id="cmt_1",
        status="queued", dm_message="test message", dm_id="dm_fail_1", idempotency_key="r1:usr_1",
        attempts=3,  # Max retries in tests is 3
        next_attempt_at=datetime.datetime.utcnow() - datetime.timedelta(seconds=1)
    )
    db.add(job)
    db.commit()

    mock_get.return_value = MagicMock(status_code=200, json=lambda: {"dm_id": "dm_fail_1", "status": "failed"})

    reconcile_dms_once(db)
    db.refresh(job)

    assert job.status == "failed"
    assert job.attempts == 3

@patch("httpx.Client.get")
def test_reconciliation_still_queued(mock_get, client, db):
    """Tests that a 'queued' status from PseudoGram keeps status as queued and defers check."""
    job = DMJob(
        rule_id="r1", recipient_user_id="usr_1", comment_id="cmt_1",
        status="queued", dm_message="test message", dm_id="dm_pending_1", idempotency_key="r1:usr_1",
        attempts=1, next_attempt_at=datetime.datetime.utcnow() - datetime.timedelta(seconds=1)
    )
    db.add(job)
    db.commit()

    mock_get.return_value = MagicMock(status_code=200, json=lambda: {"dm_id": "dm_pending_1", "status": "queued"})

    reconcile_dms_once(db)
    db.refresh(job)

    assert job.status == "queued"
    assert job.dm_id == "dm_pending_1"
    assert (job.next_attempt_at - datetime.datetime.utcnow()).total_seconds() > 5.0
