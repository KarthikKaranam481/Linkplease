import datetime
import uuid
from sqlalchemy import Column, String, DateTime, Boolean
from app.database import Base

def generate_uuid():
    return uuid.uuid4().hex

class Rule(Base):
    __tablename__ = "rules"

    id = Column(String(50), primary_key=True, default=generate_uuid)
    keyword = Column(String(100), nullable=False, index=True)
    dm_message = Column(String(1000), nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    active = Column(Boolean, default=True, nullable=False)
