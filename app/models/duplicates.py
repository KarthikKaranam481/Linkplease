import datetime
from sqlalchemy import Column, Integer, String, DateTime
from app.database import Base

class DuplicateBlocked(Base):
    __tablename__ = "duplicates_blocked"

    id = Column(Integer, primary_key=True, autoincrement=True)
    comment_id = Column(String(50), nullable=False)
    rule_id = Column(String(50), nullable=False)
    user_id = Column(String(50), nullable=False)
    blocked_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
