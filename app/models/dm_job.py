import datetime
import uuid
from sqlalchemy import Column, String, DateTime, Integer, ForeignKey
from app.database import Base

def generate_uuid():
    return uuid.uuid4().hex

class DMJob(Base):
    __tablename__ = "dm_jobs"

    id = Column(String(50), primary_key=True, default=generate_uuid)
    rule_id = Column(String(50), ForeignKey("rules.id"), nullable=False)
    recipient_user_id = Column(String(50), nullable=False)
    comment_id = Column(String(50), ForeignKey("comments.comment_id"), nullable=False)
    status = Column(String(20), default="queued", nullable=False)  # 'queued', 'sending', 'sent', 'failed', 'cancelled'
    attempts = Column(Integer, default=0, nullable=False)
    dm_id = Column(String(50), nullable=True)  # returned by PseudoGram API
    dm_message = Column(String(1000), nullable=False)  # The message text to send
    idempotency_key = Column(String(255), unique=True, nullable=False)  # rule_id:recipient_user_id
    next_attempt_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    error_message = Column(String(1000), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow, nullable=False)
