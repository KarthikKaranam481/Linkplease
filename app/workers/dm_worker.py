import datetime
import logging
import threading
import time
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.event import WebhookEvent
from app.models.comment import Comment
from app.models.dm_job import DMJob
from app.models.duplicates import DuplicateBlocked
from app.config import settings
from app.services.rate_limiter import RateLimiter
from app.services.dm_service import DMService
from app.services.reconciliation import ReconciliationService
from app.services.rule_engine import match_rules

logger = logging.getLogger(__name__)

# Event to coordinate shutdown of background threads
shutdown_event = threading.Event()
threads = []

def get_backoff_delay(attempts: int) -> float:
    """Calculates exponential backoff delay."""
    return settings.BACKOFF_FACTOR * (2 ** max(0, attempts - 1))

def process_events_once(db: Session) -> bool:
    """
    Processes a single unprocessed webhook event.
    Returns:
        bool: True if an event was processed, False otherwise.
    """
    query = db.query(WebhookEvent).filter(WebhookEvent.processed_at.is_(None))
    if not db.bind.url.drivername.startswith("sqlite"):
        query = query.with_for_update(skip_locked=True)
    
    db_event = query.order_by(WebhookEvent.received_at.asc()).limit(1).first()

    if not db_event:
        db.rollback()
        return False

    payload = db_event.payload
    event_type = db_event.event_type

    try:
        if event_type == "comment.created":
            data = payload.get("data", {})
            comment_id = data.get("comment_id")
            post_id = data.get("post_id")
            text = data.get("text")
            created_at_str = data.get("created_at")
            from_user = data.get("from", {})
            user_id = from_user.get("user_id")
            username = from_user.get("username")

            if created_at_str:
                created_at = datetime.datetime.fromisoformat(created_at_str.replace("Z", "+00:00"))
            else:
                created_at = datetime.datetime.utcnow()

            # Upsert comment
            comment = db.query(Comment).filter(Comment.comment_id == comment_id).first()
            if comment:
                if comment.status == "deleted":
                    logger.info(f"Skipping rule matching for comment {comment_id} as it is already marked deleted.")
                else:
                    logger.info(f"Comment {comment_id} already exists in created state.")
            else:
                comment = Comment(
                    comment_id=comment_id,
                    post_id=post_id,
                    user_id=user_id,
                    username=username,
                    text=text,
                    status="created",
                    created_at=created_at
                )
                db.add(comment)
                db.flush()

                # Run rules engine
                matched_rules = match_rules(db, text)
                for rule in matched_rules:
                    idempotency_key = f"{rule.id}:{user_id}"
                    try:
                        # Savepoint to isolate unique constraint failure
                        with db.begin_nested():
                            job = DMJob(
                                rule_id=rule.id,
                                recipient_user_id=user_id,
                                comment_id=comment_id,
                                status="queued",
                                dm_message=rule.dm_message,
                                idempotency_key=idempotency_key
                            )
                            db.add(job)
                        logger.info(f"DM Job queued for user {user_id} and rule {rule.id}")
                    except Exception:
                        # Catch unique constraint: Record duplicate blocked!
                        db_blocked = DuplicateBlocked(
                            comment_id=comment_id,
                            rule_id=rule.id,
                            user_id=user_id
                        )
                        db.add(db_blocked)
                        logger.info(f"Duplicate DM blocked for user {user_id} and rule {rule.id}")

        elif event_type == "comment.deleted":
            data = payload.get("data", {})
            comment_id = data.get("comment_id")

            # Upsert comment to 'deleted' status
            comment = db.query(Comment).filter(Comment.comment_id == comment_id).first()
            if comment:
                comment.status = "deleted"
                comment.deleted_at = datetime.datetime.utcnow()
            else:
                comment = Comment(
                    comment_id=comment_id,
                    post_id="",
                    user_id="",
                    username="",
                    text="",
                    status="deleted",
                    created_at=datetime.datetime.utcnow(),
                    deleted_at=datetime.datetime.utcnow()
                )
                db.add(comment)
            
            db.flush()

            # Cancel active unsent DM jobs for this comment
            cancelled_rows = db.query(DMJob).filter(
                DMJob.comment_id == comment_id,
                DMJob.status == "queued",
                DMJob.dm_id.is_(None)
            ).update(
                {"status": "cancelled", "error_message": "Comment was deleted before send"},
                synchronize_session=False
            )
            if cancelled_rows > 0:
                logger.info(f"Cancelled {cancelled_rows} queued DM job(s) for deleted comment {comment_id}")

        db_event.processed_at = datetime.datetime.utcnow()
        db.commit()

    except Exception as e:
        db.rollback()
        logger.error(f"Poison pill event error on event {db_event.event_id}: {e}", exc_info=True)
        db_event.processed_at = datetime.datetime.utcnow()
        db.commit()

    return True

def send_dms_once(db: Session) -> bool:
    """
    Fetches a single unsent queued job and attempts to send it.
    Returns:
        bool: True if a job was processed, False otherwise.
    """
    now = datetime.datetime.utcnow()
    query = (
        db.query(DMJob)
        .filter(
            DMJob.status == "queued",
            DMJob.dm_id.is_(None),
            DMJob.next_attempt_at <= now
        )
    )

    if not db.bind.url.drivername.startswith("sqlite"):
        query = query.with_for_update(skip_locked=True)

    job = query.limit(1).first()

    if not job:
        db.rollback()
        return False

    # Check if comment was deleted
    comment = db.query(Comment).filter(Comment.comment_id == job.comment_id).first()
    if comment and comment.status == "deleted":
        job.status = "cancelled"
        job.error_message = "Comment was deleted before DM could be sent."
        db.commit()
        logger.info(f"Job {job.id} cancelled because comment {job.comment_id} was deleted.")
        return True

    # Check rate limits
    wait_seconds = RateLimiter.acquire_slot(db)
    if wait_seconds > 0.0:
        job.next_attempt_at = datetime.datetime.utcnow() + datetime.timedelta(seconds=wait_seconds)
        db.commit()
        logger.info(f"Rate limit restriction active. Deferring job {job.id} by {wait_seconds:.2f}s")
        return True

    # Make API call
    result = DMService.send_dm(db, job)

    if result == "success":
        # Keep queued but set reconciliation check time
        job.next_attempt_at = datetime.datetime.utcnow() + datetime.timedelta(seconds=5)
        db.commit()
        logger.info(f"Job {job.id} successfully queued with API (DM ID: {job.dm_id})")

    elif result == "rate_limit":
        now = datetime.datetime.utcnow()
        state = RateLimiter.get_or_create_state(db)
        block_until = state.block_until
        delay = (block_until - now).total_seconds() if block_until > now else 5.0
        
        job.next_attempt_at = now + datetime.timedelta(seconds=delay)
        db.commit()
        logger.info(f"Rate limited during send of job {job.id}. Deferred for {delay:.2f}s")

    elif result == "retry":
        if job.attempts >= settings.MAX_SEND_RETRIES:
            job.status = "failed"
            logger.error(f"Job {job.id} permanently failed: max retries ({settings.MAX_SEND_RETRIES}) reached.")
        else:
            delay = get_backoff_delay(job.attempts)
            job.next_attempt_at = datetime.datetime.utcnow() + datetime.timedelta(seconds=delay)
            logger.warning(f"Transient failure sending job {job.id}. Retrying in {delay}s (Attempt {job.attempts}/{settings.MAX_SEND_RETRIES})")
        db.commit()

    elif result == "failed":
        job.status = "failed"
        db.commit()
        logger.error(f"Job {job.id} permanently failed due to client error/invalid request.")

    return True

def reconcile_dms_once(db: Session) -> bool:
    """
    Fetches a single pending DM status and reconciles it.
    Returns:
        bool: True if a status check was performed, False otherwise.
    """
    now = datetime.datetime.utcnow()
    query = (
        db.query(DMJob)
        .filter(
            DMJob.status == "queued",
            DMJob.dm_id.isnot(None),
            DMJob.next_attempt_at <= now
        )
    )

    if not db.bind.url.drivername.startswith("sqlite"):
        query = query.with_for_update(skip_locked=True)

    job = query.limit(1).first()

    if not job:
        db.rollback()
        return False

    # Check rate limits before checking reconciliation GET request
    wait_seconds = RateLimiter.acquire_slot(db)
    if wait_seconds > 0.0:
        job.next_attempt_at = datetime.datetime.utcnow() + datetime.timedelta(seconds=wait_seconds)
        db.commit()
        return True

    # Poll status
    status = ReconciliationService.check_delivery_status(db, job)

    if status == "delivered":
        job.status = "sent"
        db.commit()
        logger.info(f"Job {job.id} confirmed delivered (DM ID: {job.dm_id})")

    elif status == "failed":
        if job.attempts < settings.MAX_SEND_RETRIES:
            delay = get_backoff_delay(job.attempts)
            job.dm_id = None
            job.next_attempt_at = datetime.datetime.utcnow() + datetime.timedelta(seconds=delay)
            logger.warning(
                f"Delivery failed for job {job.id}. Scheduling retry "
                f"(Attempt {job.attempts + 1}/{settings.MAX_SEND_RETRIES}) in {delay}s"
            )
        else:
            job.status = "failed"
            logger.error(f"Delivery failed for job {job.id} and max retries reached. Marking failed.")
        db.commit()

    elif status == "queued":
        job.next_attempt_at = datetime.datetime.utcnow() + datetime.timedelta(seconds=10)
        db.commit()
        logger.debug(f"Job {job.id} still queued in PseudoGram API. Will check again later.")

    elif status == "rate_limit":
        state = RateLimiter.get_or_create_state(db)
        block_until = state.block_until
        delay = (block_until - datetime.datetime.utcnow()).total_seconds() if block_until > datetime.datetime.utcnow() else 10.0
        job.next_attempt_at = datetime.datetime.utcnow() + datetime.timedelta(seconds=delay)
        db.commit()
        logger.info(f"Rate limited during reconciliation of job {job.id}. Deferred for {delay:.2f}s")

    elif status == "error":
        job.next_attempt_at = datetime.datetime.utcnow() + datetime.timedelta(seconds=5)
        db.commit()

    return True

def run_event_processor_loop():
    logger.info("Starting Webhook Event Processor Worker thread...")
    while not shutdown_event.is_set():
        try:
            db = SessionLocal()
            try:
                processed = process_events_once(db)
                if not processed:
                    time.sleep(0.5)
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Error in event processor loop: {e}", exc_info=True)
            time.sleep(1.0)

def run_sender_loop():
    logger.info("Starting DM Sender Worker thread...")
    while not shutdown_event.is_set():
        try:
            db = SessionLocal()
            try:
                processed = send_dms_once(db)
                if not processed:
                    time.sleep(0.5)
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Error in sender loop: {e}", exc_info=True)
            time.sleep(1.0)

def run_reconciler_loop():
    logger.info("Starting DM Reconciliation Worker thread...")
    while not shutdown_event.is_set():
        try:
            db = SessionLocal()
            try:
                processed = reconcile_dms_once(db)
                if not processed:
                    time.sleep(1.0)
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Error in reconciler loop: {e}", exc_info=True)
            time.sleep(1.0)

def start_workers():
    """Starts all background worker threads."""
    global threads
    shutdown_event.clear()
    
    t_processor = threading.Thread(target=run_event_processor_loop, name="WebhookEventProcessorWorker", daemon=True)
    t_sender = threading.Thread(target=run_sender_loop, name="DMSenderWorker", daemon=True)
    t_reconciler = threading.Thread(target=run_reconciler_loop, name="DMReconciliationWorker", daemon=True)
    
    threads = [t_processor, t_sender, t_reconciler]
    for t in threads:
        t.start()
    logger.info("Started LinkPlease background workers.")

def stop_workers():
    """Stops all background worker threads."""
    logger.info("Signalling background workers to shutdown...")
    shutdown_event.set()
    for t in threads:
        t.join(timeout=5.0)
    logger.info("LinkPlease background workers stopped.")
