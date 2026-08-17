from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.database import get_db
from app.models.dm_job import DMJob
from app.models.duplicates import DuplicateBlocked

router = APIRouter(tags=["Stats"])

@router.get("/stats")
def get_stats(db: Session = Depends(get_db)):
    """
    Returns accurate statistics about DM jobs, derived from persistent state.
    """
    # sent: status is 'sent' (delivered confirmed)
    sent_count = db.query(func.count(DMJob.id)).filter(DMJob.status == "sent").scalar() or 0

    # failed: status is 'failed' (exhausted retries or client errors)
    failed_count = db.query(func.count(DMJob.id)).filter(DMJob.status == "failed").scalar() or 0

    # queued: status is 'queued' (both unsent and waiting reconciliation)
    queued_count = db.query(func.count(DMJob.id)).filter(DMJob.status == "queued").scalar() or 0

    # duplicates_blocked: entries in duplicates_blocked table
    duplicates_blocked_count = db.query(func.count(DuplicateBlocked.id)).scalar() or 0

    return {
        "sent": sent_count,
        "failed": failed_count,
        "queued": queued_count,
        "duplicates_blocked": duplicates_blocked_count
    }
