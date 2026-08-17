from app.models.dm_job import DMJob
from app.models.duplicates import DuplicateBlocked
from app.workers.dm_worker import process_events_once

def test_concurrency_race_condition(client, db):
    """
    Verifies that the database unique constraint blocks duplicate DM job creation
    when two separate events are processed for the same user and rule,
    and logs the blocked duplicate correctly.
    """
    # 1. Create rule
    client.post("/rules", json={"keyword": "PRICE", "dm_message": "Price list is here"})

    # 2. Enqueue Webhook Event 1
    client.post("/webhook", json={
        "event_id": "evt_race_1",
        "event_type": "comment.created",
        "sent_at": "2026-08-10T09:14:00.000Z",
        "data": {
            "comment_id": "cmt_race_1",
            "post_id": "post_1",
            "text": "Send PRICE details",
            "created_at": "2026-08-10T09:14:00.000Z",
            "from": {
                "user_id": "usr_race_1",
                "username": "racer"
            }
        }
    })

    # 3. Enqueue Webhook Event 2
    client.post("/webhook", json={
        "event_id": "evt_race_2",
        "event_type": "comment.created",
        "sent_at": "2026-08-10T09:14:01.000Z",
        "data": {
            "comment_id": "cmt_race_2",
            "post_id": "post_1",
            "text": "What is the PRICE?",
            "created_at": "2026-08-10T09:14:01.000Z",
            "from": {
                "user_id": "usr_race_1",  # Same user!
                "username": "racer"
            }
        }
    })

    # 4. Process the events sequentially
    # Event 1 will successfully create the DM Job
    processed_first = process_events_once(db)
    assert processed_first is True

    # Event 2 will violate the unique constraint and be recorded as duplicates_blocked
    processed_second = process_events_once(db)
    assert processed_second is True

    # 5. Verify exactly one DM job was created
    jobs = db.query(DMJob).filter(DMJob.recipient_user_id == "usr_race_1").all()
    assert len(jobs) == 1

    # 6. Verify exactly one duplicate was blocked
    duplicates = db.query(DuplicateBlocked).filter(DuplicateBlocked.user_id == "usr_race_1").all()
    assert len(duplicates) == 1
    assert duplicates[0].comment_id == "cmt_race_2"
