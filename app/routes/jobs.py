import datetime
from typing import Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.dm_job import DMJob

router = APIRouter(prefix="/jobs", tags=["Jobs & Operations"])

@router.get("")
def list_jobs(
    status: Optional[str] = Query(None, description="Filter jobs by status"),
    limit: int = Query(50, le=100),
    db: Session = Depends(get_db)
):
    """
    Operator endpoint to view and monitor DM jobs in the queue.
    Allows inspection of recipient, rule, attempts, errors, and timestamps.
    """
    query = db.query(DMJob)
    if status:
        query = query.filter(DMJob.status == status)
    
    jobs = query.order_by(DMJob.updated_at.desc()).limit(limit).all()
    
    return [
        {
            "id": job.id,
            "rule_id": job.rule_id,
            "recipient_user_id": job.recipient_user_id,
            "comment_id": job.comment_id,
            "status": job.status,
            "attempts": job.attempts,
            "dm_id": job.dm_id,
            "dm_message": job.dm_message,
            "next_attempt_at": job.next_attempt_at.isoformat(),
            "error_message": job.error_message,
            "created_at": job.created_at.isoformat(),
            "updated_at": job.updated_at.isoformat()
        }
        for job in jobs
    ]

@router.post("/retry-failed", status_code=status.HTTP_200_OK)
def retry_failed_jobs(db: Session = Depends(get_db)):
    """
    Bulk reschedules all permanently failed jobs back into the active queue.
    Useful for system recovery after recovering from a downstream gateway outage.
    """
    failed_jobs = db.query(DMJob).filter(DMJob.status == "failed").all()
    count = 0
    now = datetime.datetime.utcnow()
    for job in failed_jobs:
        job.status = "queued"
        job.attempts = 0
        job.dm_id = None
        job.error_message = None
        job.next_attempt_at = now
        count += 1
        
    db.commit()
    return {"status": "ok", "retried_count": count}
