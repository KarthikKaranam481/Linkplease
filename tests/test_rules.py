from app.services.rule_engine import match_rules
from app.models.rule import Rule

def test_create_rule_success(client):
    """Tests that a valid rule can be created successfully."""
    response = client.post("/rules", json={"keyword": "PRICE", "dm_message": "Price list is here"})
    assert response.status_code == 201
    data = response.json()
    assert "rule_id" in data
    assert data["keyword"] == "PRICE"
    assert data["dm_message"] == "Price list is here"

def test_create_rule_invalid(client):
    """Tests that invalid rules (missing fields) are rejected."""
    # Missing keyword
    response = client.post("/rules", json={"dm_message": "No keyword"})
    assert response.status_code == 422

    # Missing message
    response = client.post("/rules", json={"keyword": "PRICE"})
    assert response.status_code == 422

    # Empty keyword
    response = client.post("/rules", json={"keyword": "", "dm_message": "Empty keyword"})
    assert response.status_code == 422

def test_rule_matching(db):
    """Tests the case-insensitive substring matching of the rule engine."""
    rule1 = Rule(keyword="PRICE", dm_message="Info on price")
    rule2 = Rule(keyword="discount", dm_message="Info on discount")
    db.add(rule1)
    db.add(rule2)
    db.commit()

    # Mixed case match
    matches = match_rules(db, "What is the PrIcE please?")
    assert len(matches) == 1
    assert matches[0].id == rule1.id

    # Substring in middle of sentence match
    matches = match_rules(db, "Give me a discount please.")
    assert len(matches) == 1
    assert matches[0].id == rule2.id

    # Multiple match
    matches = match_rules(db, "price and discount info")
    assert len(matches) == 2
    matched_ids = {r.id for r in matches}
    assert rule1.id in matched_ids
    assert rule2.id in matched_ids

    # Unrelated comment - no match
    matches = match_rules(db, "hello there!")
    assert len(matches) == 0
