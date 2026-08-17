import logging
import httpx
from sqlalchemy.orm import Session
from app.config import settings
from app.models.dm_job import DMJob
from app.services.rate_limiter import RateLimiter

logger = logging.getLogger(__name__)

class DMService:
    @staticmethod
    def send_dm(db: Session, job: DMJob) -> str:
        """
        Sends a DM request to the external PseudoGram API.
        This handles the HTTP request, handles rate limits, transient errors,
        and permanent failures.
        Returns:
            str: One of 'success', 'retry', 'rate_limit', 'failed'.
        """
        url = f"{settings.PSEUDOGRAM_BASE_URL.rstrip('/')}/v1/dm/send"
        headers = {
            "X-API-Key": settings.PSEUDOGRAM_API_KEY,
            "Idempotency-Key": job.idempotency_key,
            "Content-Type": "application/json"
        }
        payload = {
            "recipient_user_id": job.recipient_user_id,
            "message": job.dm_message,
            "comment_id": job.comment_id
        }

        # Log attempt
        logger.info(
            f"Attempting to send DM (Job ID: {job.id}, "
            f"Recipient: {job.recipient_user_id}, Attempt: {job.attempts + 1})"
        )

        try:
            with httpx.Client(timeout=10.0) as client:
                response = client.post(url, json=payload, headers=headers)
            
            logger.info(f"PseudoGram API responded with status {response.status_code} for job {job.id}")

            if response.status_code == 202:
                # Accepted
                data = response.json()
                job.dm_id = data.get("dm_id")
                # Do not set status to 'sent' yet, as 202 only means queued on PseudoGram's side.
                # It remains in 'queued' status in our database, but dm_id is now populated.
                job.attempts += 1
                job.error_message = None
                return "success"

            elif response.status_code == 429:
                # Rate limited
                retry_after_str = response.headers.get("Retry-After", "60")
                try:
                    retry_after = float(retry_after_str)
                except ValueError:
                    retry_after = 60.0

                # Set global rate limiter block
                RateLimiter.set_block(db, retry_after)
                
                # Reschedule without incrementing attempts towards Max Retries (since 429 is rate limiting, not a failure)
                job.error_message = "Rate limited (HTTP 429)"
                return "rate_limit"

            elif response.status_code >= 500:
                # Transient server error
                data = response.text
                job.error_message = f"Transient error {response.status_code}: {data}"
                job.attempts += 1
                return "retry"

            else:
                # Permanent failure (400, 401, 403, 404, etc.)
                data = response.text
                job.error_message = f"Permanent error {response.status_code}: {data}"
                job.attempts += 1
                return "failed"

        except httpx.RequestError as exc:
            # Connection errors, timeouts, etc. are transient
            job.error_message = f"Network error: {str(exc)}"
            job.attempts += 1
            return "retry"
