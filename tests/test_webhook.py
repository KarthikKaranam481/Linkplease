import hmac
import hashlib
import json
import datetime
from unittest.mock import patch
from app.config import settings
from app.models.event import WebhookEvent
from app.models.comment import Comment
from app.models.dm_job import DMJob
from app.workers.dm_worker import process_events_once

def calculate_sig(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()

def test_webhook_signature_verification(client):
    """Tests the HMAC-SHA256 signature verification behavior on /webhook."""
    # Temporarily enable signature verification
    with patch.object(settings, "VERIFY_SIGNATURES", True):
        # 1. Missing signature header
        payload = {
            "event_id": "evt_sig_1",
            "event_type": "comment.created",
            "sent_at": "2026-08-10T09:14:22.481Z",
            "data": {"comment_id": "cmt_sig_1"}
        }
        response = client.post("/webhook", json=payload)
        assert response.status_code == 401
        assert response.json()["detail"] == "Missing signature header"

        # 2. Invalid signature header
        response = client.post(
            "/webhook",
            json=payload,
            headers={"X-PseudoGram-Signature": "sha256=abcdef123456"}
        )
        assert response.status_code == 401
        assert response.json()["detail"] == "Signature verification failed"

        # 3. Valid signature header
        body_bytes = json.dumps(payload, separators=(',', ':')).encode("utf-8")
        sig = calculate_sig(body_bytes, settings.PSEUDOGRAM_API_KEY)
        response = client.post(
            "/webhook",
            content=body_bytes,
            headers={"X-PseudoGram-Signature": sig, "Content-Type": "application/json"}
        )
        assert response.status_code == 200

        # 4. Modified request body (fails signature verification)
        modified_body = body_bytes + b" "
        response = client.post(
            "/webhook",
            content=modified_body,
            headers={"X-PseudoGram-Signature": sig, "Content-Type": "application/json"}
        )
        assert response.status_code == 401

def test_event_deduplication(client, db):
    """Tests that sending the exact same event_id twice results in only one DB event record."""
    payload = {
        "event_id": "evt_dup_1",
        "event_type": "comment.created",
        "sent_at": "2026-08-10T09:14:22.481Z",
        "data": {
            "comment_id": "cmt_dup_1",
            "post_id": "post_dup_1",
            "text": "PRICE please",
            "created_at": "2026-08-10T09:14:21.900Z",
            "from": {
                "user_id": "usr_dup_1",
                "username": "user1"
            }
        }
    }

    # First delivery
    response1 = client.post("/webhook", json=payload)
    assert response1.status_code == 200

    # Second delivery
    response2 = client.post("/webhook", json=payload)
    assert response2.status_code == 200
    assert response2.json()["reason"] == "duplicate_event"

    # Verify database has exactly one event
    events = db.query(WebhookEvent).filter(WebhookEvent.event_id == "evt_dup_1").all()
    assert len(events) == 1

def test_out_of_order_deleted_comment(client, db):
    """Tests comment.deleted arriving before comment.created prevents DM jobs."""
    # Create rule first
    client.post("/rules", json={"keyword": "PRICE", "dm_message": "Price list is here"})

    # 1. Deliver comment.deleted webhook
    delete_payload = {
        "event_id": "evt_del_early",
        "event_type": "comment.deleted",
        "sent_at": "2026-08-10T09:15:00.000Z",
        "data": {
            "comment_id": "cmt_ooo_1"
        }
    }
    response = client.post("/webhook", json=delete_payload)
    assert response.status_code == 200

    # Run processor to handle deletion event
    process_events_once(db)

    # Verify comment in database is marked deleted
    comment = db.query(Comment).filter(Comment.comment_id == "cmt_ooo_1").first()
    assert comment is not None
    assert comment.status == "deleted"

    # 2. Deliver comment.created webhook (out-of-order)
    create_payload = {
        "event_id": "evt_cre_late",
        "event_type": "comment.created",
        "sent_at": "2026-08-10T09:14:22.481Z",
        "data": {
            "comment_id": "cmt_ooo_1",
            "post_id": "post_1",
            "text": "PRICE please",
            "created_at": "2026-08-10T09:14:21.900Z",
            "from": {
                "user_id": "usr_ooo_1",
                "username": "user1"
            }
        }
    }
    response = client.post("/webhook", json=create_payload)
    assert response.status_code == 200

    # Run processor to process created event
    process_events_once(db)

    # Verify that comment status remains 'deleted' and NO DM Job was created
    comment = db.query(Comment).filter(Comment.comment_id == "cmt_ooo_1").first()
    assert comment.status == "deleted"

    jobs = db.query(DMJob).filter(DMJob.comment_id == "cmt_ooo_1").all()
    assert len(jobs) == 0
