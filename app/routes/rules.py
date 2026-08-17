from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.rule import Rule
from app.schemas.rule import RuleCreate, RuleResponse

router = APIRouter(tags=["Rules"])

@router.post("/rules", response_model=RuleResponse, status_code=status.HTTP_201_CREATED)
def create_rule(rule_in: RuleCreate, db: Session = Depends(get_db)):
    """
    Creates a new creator rule for auto-DMing based on keyword matching.
    """
    db_rule = Rule(
        keyword=rule_in.keyword,
        dm_message=rule_in.dm_message
    )
    db.add(db_rule)
    db.commit()
    db.refresh(db_rule)

    return RuleResponse(
        rule_id=db_rule.id,
        keyword=db_rule.keyword,
        dm_message=db_rule.dm_message
    )
