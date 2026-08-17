from app.models.dm_job import DMJob
from app.models.duplicates import DuplicateBlocked
from app.workers.dm_worker import process_events_once

def test_user_rule_idempotency(client, db):
    """
    Tests the business invariant: ONE DM PER USER PER RULE.
    Two different comments from the same user triggering the same rule
    should result in only one DM Job and one DuplicateBlocked count.
    """
    # 1. Create a rule
    rule_res = client.post("/rules", json={"keyword": "PRICE", "dm_message": "Price list is here"})
    rule_id = rule_res.json()["rule_id"]

    # 2. Deliver first comment (matches PRICE)
    payload1 = {
        "event_id": "evt_idemp_1",
        "event_type": "comment.created",
        "sent_at": "2026-08-10T09:14:00.000Z",
        "data": {
            "comment_id": "cmt_idemp_1",
            "post_id": "post_1",
            "text": "How much is the PRICE?",
            "created_at": "2026-08-10T09:14:00.000Z",
            "from": {
                "user_id": "usr_idemp_1",
                "username": "user1"
            }
        }
    }
    client.post("/webhook", json=payload1)
    process_events_once(db)

    # Verify DM job created
    jobs = db.query(DMJob).filter(DMJob.recipient_user_id == "usr_idemp_1").all()
    assert len(jobs) == 1
    assert jobs[0].status == "queued"
    assert jobs[0].rule_id == rule_id

    # 3. Deliver second comment from SAME user (matches PRICE)
    payload2 = {
        "event_id": "evt_idemp_2",
        "event_type": "comment.created",
        "sent_at": "2026-08-10T09:15:00.000Z",
        "data": {
            "comment_id": "cmt_idemp_2",
            "post_id": "post_1",
            "text": "What is the PRICE again?",
            "created_at": "2026-08-10T09:15:00.000Z",
            "from": {
                "user_id": "usr_idemp_1",
                "username": "user1"
            }
        }
    }
    client.post("/webhook", json=payload2)
    process_events_once(db)

    # Verify that NO new job was created
    jobs = db.query(DMJob).filter(DMJob.recipient_user_id == "usr_idemp_1").all()
    assert len(jobs) == 1

    # Verify a blocked duplicate was recorded
    duplicates = db.query(DuplicateBlocked).filter(DuplicateBlocked.user_id == "usr_idemp_1").all()
    assert len(duplicates) == 1
    assert duplicates[0].rule_id == rule_id
    assert duplicates[0].comment_id == "cmt_idemp_2"
