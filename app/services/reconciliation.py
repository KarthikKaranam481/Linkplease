import logging
import httpx
from sqlalchemy.orm import Session
from app.config import settings
from app.models.dm_job import DMJob
from app.services.rate_limiter import RateLimiter

logger = logging.getLogger(__name__)

class ReconciliationService:
    @staticmethod
    def check_delivery_status(db: Session, job: DMJob) -> str:
        """
        Queries the PseudoGram API to reconcile the delivery status of a DM.
        Returns:
            str: 'delivered', 'failed', 'queued', 'rate_limit', 'error'
        """
        if not job.dm_id:
            return "error"

        url = f"{settings.PSEUDOGRAM_BASE_URL.rstrip('/')}/v1/dm/{job.dm_id}"
        headers = {
            "X-API-Key": settings.PSEUDOGRAM_API_KEY
        }

        logger.info(f"Reconciling status for DM ID: {job.dm_id} (Job ID: {job.id})")

        try:
            with httpx.Client(timeout=10.0) as client:
                response = client.get(url, headers=headers)

            if response.status_code == 200:
                data = response.json()
                status = data.get("status")
                logger.info(f"Reconciliation response for DM {job.dm_id}: {status}")
                return status  # 'delivered', 'failed', 'queued'

            elif response.status_code == 429:
                retry_after_str = response.headers.get("Retry-After", "60")
                try:
                    retry_after = float(retry_after_str)
                except ValueError:
                    retry_after = 60.0

                RateLimiter.set_block(db, retry_after)
                return "rate_limit"

            elif response.status_code >= 500:
                logger.warning(f"Transient error {response.status_code} reconciling DM {job.dm_id}")
                return "error"

            else:
                logger.error(f"Permanent error {response.status_code} reconciling DM {job.dm_id}: {response.text}")
                return "failed"

        except httpx.RequestError as exc:
            logger.warning(f"Network error reconciling DM {job.dm_id}: {exc}")
            return "error"
