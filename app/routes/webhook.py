import logging
from fastapi import APIRouter, Depends, Request, status, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.event import WebhookEvent
from app.schemas.webhook import WebhookPayload
from app.services.signature_verifier import verify_webhook_signature

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Webhooks"])

@router.post("/webhook", status_code=status.HTTP_200_OK)
async def receive_webhook(
    request: Request,
    db: Session = Depends(get_db),
    _signature: None = Depends(verify_webhook_signature)
):
    """
    Receives incoming webhook events from PseudoGram.
    Validates payload, verifies the signature, checks for duplicate events,
    persists the event to the database, and returns HTTP 200 immediately.
    """
    try:
        payload_json = await request.json()
        # Validate JSON structure against schema
        payload = WebhookPayload(**payload_json)
    except Exception as e:
        logger.warning(f"Invalid webhook payload: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid payload structure"
        )

    # 1. Check for duplicate event (Event Idempotency)
    existing_event = db.query(WebhookEvent).filter(WebhookEvent.event_id == payload.event_id).first()
    if existing_event:
        logger.info(f"Duplicate webhook event ignored (Event ID: {payload.event_id})")
        return {"status": "ignored", "reason": "duplicate_event"}

    # 2. Persist raw event to database (transactional outbox)
    db_event = WebhookEvent(
        event_id=payload.event_id,
        event_type=payload.event_type,
        payload=payload_json
    )
    db.add(db_event)
    db.commit()

    logger.info(f"Received and enqueued webhook event {payload.event_id} ({payload.event_type})")
    return {"status": "enqueued"}
