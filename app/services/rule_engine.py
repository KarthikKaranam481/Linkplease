from sqlalchemy.orm import Session
from app.models.rule import Rule

def match_rules(db: Session, text: str) -> list[Rule]:
    """
    Matches the comment text against active rules.
    Matching is case-insensitive substring matching anywhere in the comment text.
    """
    if not text:
        return []
    
    active_rules = db.query(Rule).filter(Rule.active == True).all()
    matched = []
    text_lower = text.lower()
    
    for rule in active_rules:
        if rule.keyword.lower() in text_lower:
            matched.append(rule)
            
    return matched
