from app.models.dm_job import DMJob
from app.models.duplicates import DuplicateBlocked

def test_stats_endpoint(client, db):
    """
    Tests that the GET /stats endpoint accurately calculates stats
    from persistent DB state.
    """
    # Verify initial stats are all zeros
    res = client.get("/stats")
    assert res.status_code == 200
    data = res.json()
    assert data == {"sent": 0, "failed": 0, "queued": 0, "duplicates_blocked": 0}

    # Populate mock DMJobs
    # 2 sent
    db.add(DMJob(rule_id="r", recipient_user_id="u1", comment_id="c1", status="sent", dm_message="test message", idempotency_key="r:u1"))
    db.add(DMJob(rule_id="r", recipient_user_id="u2", comment_id="c2", status="sent", dm_message="test message", idempotency_key="r:u2"))
    # 1 failed
    db.add(DMJob(rule_id="r", recipient_user_id="u3", comment_id="c3", status="failed", dm_message="test message", idempotency_key="r:u3"))
    # 3 queued
    db.add(DMJob(rule_id="r", recipient_user_id="u4", comment_id="c4", status="queued", dm_message="test message", idempotency_key="r:u4"))
    db.add(DMJob(rule_id="r", recipient_user_id="u5", comment_id="c5", status="queued", dm_message="test message", idempotency_key="r:u5"))
    db.add(DMJob(rule_id="r", recipient_user_id="u6", comment_id="c6", status="queued", dm_message="test message", idempotency_key="r:u6"))
    # 1 cancelled (should not count in stats queued/sent/failed)
    db.add(DMJob(rule_id="r", recipient_user_id="u7", comment_id="c7", status="cancelled", dm_message="test message", idempotency_key="r:u7"))

    # Populate 4 duplicate blocked records
    for i in range(4):
        db.add(DuplicateBlocked(comment_id=f"c_dup_{i}", rule_id="r", user_id=f"u_dup_{i}"))

    db.commit()

    # Query /stats
    res = client.get("/stats")
    assert res.status_code == 200
    data = res.json()
    assert data["sent"] == 2
    assert data["failed"] == 1
    assert data["queued"] == 3
    assert data["duplicates_blocked"] == 4
