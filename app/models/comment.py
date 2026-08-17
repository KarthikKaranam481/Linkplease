import datetime
from sqlalchemy import Column, String, DateTime, Text
from app.database import Base

class Comment(Base):
    __tablename__ = "comments"

    comment_id = Column(String(50), primary_key=True)
    post_id = Column(String(50), nullable=False)
    user_id = Column(String(50), nullable=False, index=True)
    username = Column(String(100), nullable=False)
    text = Column(Text, nullable=False)
    status = Column(String(20), default="created", nullable=False)  # 'created' or 'deleted'
    created_at = Column(DateTime, nullable=False)
    deleted_at = Column(DateTime, nullable=True)
