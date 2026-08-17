import datetime
from sqlalchemy import Column, String, DateTime, JSON
from app.database import Base

class WebhookEvent(Base):
    __tablename__ = "webhook_events"

    # event_id is unique and serves as the primary key to enforce event-level idempotency
    event_id = Column(String(50), primary_key=True)
    event_type = Column(String(50), nullable=False)
    payload = Column(JSON, nullable=False)
    received_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    processed_at = Column(DateTime, nullable=True)
