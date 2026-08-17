import datetime
from sqlalchemy import Column, String, DateTime, JSON
from app.database import Base

class RateLimiterState(Base):
    __tablename__ = "rate_limiter"

    key = Column(String(50), primary_key=True, default="pseudogram_api")
    block_until = Column(DateTime, default=lambda: datetime.datetime(1970, 1, 1), nullable=False)
    # List of timestamps representing request history
    last_requests = Column(JSON, default=list, nullable=False)
