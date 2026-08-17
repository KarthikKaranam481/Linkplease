from typing import Optional
from pydantic import BaseModel, Field

class Commenter(BaseModel):
    user_id: str
    username: str

class CommentData(BaseModel):
    comment_id: str
    post_id: Optional[str] = None
    text: Optional[str] = None
    created_at: Optional[str] = None
    from_user: Optional[Commenter] = Field(None, alias="from")

class WebhookPayload(BaseModel):
    event_id: str
    event_type: str
    sent_at: str
    data: CommentData
