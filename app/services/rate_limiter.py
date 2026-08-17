import datetime
import logging
from sqlalchemy.orm import Session
from sqlalchemy import select
from app.models.rate_limit import RateLimiterState
from app.config import settings

logger = logging.getLogger(__name__)

class RateLimiter:
    @staticmethod
    def get_or_create_state(db: Session) -> RateLimiterState:
        """Retrieves or initializes the rate limiter state."""
        state = db.execute(
            select(RateLimiterState).where(RateLimiterState.key == "pseudogram_api")
        ).scalar_one_or_none()
        if not state:
            state = RateLimiterState(key="pseudogram_api", last_requests=[])
            db.add(state)
            try:
                db.commit()
            except Exception:
                db.rollback()
                # If concurrent worker created it, query again
                state = db.execute(
                    select(RateLimiterState).where(RateLimiterState.key == "pseudogram_api")
                ).scalar_one()
        return state

    @staticmethod
    def acquire_slot(db: Session) -> float:
        """
        Locks the rate limiter state and checks if a request slot is available.
        Returns:
            float: Number of seconds to wait if rate-limited or blocked, or 0.0 if slot acquired.
        """
        # Ensure state row exists first
        RateLimiter.get_or_create_state(db)

        # Lock the row to prevent concurrent workers from race conditions
        state = db.execute(
            select(RateLimiterState)
            .where(RateLimiterState.key == "pseudogram_api")
            .with_for_update()
        ).scalar_one()

        now = datetime.datetime.utcnow()

        # 1. Check if we are currently blocked (e.g., from Retry-After)
        if state.block_until > now:
            wait_seconds = (state.block_until - now).total_seconds()
            db.rollback() # Release lock
            return max(0.1, wait_seconds)

        # 2. Filter requests in the rolling window
        window_start = now - datetime.timedelta(seconds=settings.RATE_WINDOW_SECONDS)
        valid_requests = []
        for req_time_str in state.last_requests:
            try:
                req_time = datetime.datetime.fromisoformat(req_time_str)
                if req_time > window_start:
                    valid_requests.append(req_time_str)
            except ValueError:
                continue

        # 3. Check count limit
        if len(valid_requests) >= settings.RATE_LIMIT:
            # Calculate wait until the oldest request expires
            oldest_req = datetime.datetime.fromisoformat(valid_requests[0])
            wait_seconds = (oldest_req + datetime.timedelta(seconds=settings.RATE_WINDOW_SECONDS) - now).total_seconds()
            # Update clean list in DB to free up stale items
            state.last_requests = valid_requests
            db.commit() # Commit updates and release lock
            return max(0.1, wait_seconds)

        # 4. Slot acquired: record request timestamp and commit
        state.last_requests = valid_requests + [now.isoformat()]
        db.commit()
        return 0.0

    @staticmethod
    def set_block(db: Session, retry_after_seconds: float):
        """Sets a block_until timestamp because the API returned a 429 Rate Limit."""
        RateLimiter.get_or_create_state(db)

        state = db.execute(
            select(RateLimiterState)
            .where(RateLimiterState.key == "pseudogram_api")
            .with_for_update()
        ).scalar_one()

        block_time = datetime.datetime.utcnow() + datetime.timedelta(seconds=retry_after_seconds)
        state.block_until = block_time
        db.commit()
        logger.warning(
            f"Rate limit hit! API blocked until {block_time.isoformat()} "
            f"(Retry-After: {retry_after_seconds}s)"
        )
