import os
import pytest
from fastapi.testclient import TestClient

# Set environment variables for testing before importing application modules
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["VERIFY_SIGNATURES"] = "False"
os.environ["PSEUDOGRAM_API_KEY"] = "test_api_key"
os.environ["MAX_SEND_RETRIES"] = "3"
os.environ["BACKOFF_FACTOR"] = "0.1"  # Keep backoff fast for tests
os.environ["TESTING"] = "True"        # Suppress starting background workers in tests

from app.database import Base, engine, SessionLocal, get_db
from app.main import app

# Expose TestingSessionLocal as an alias to SessionLocal for tests (e.g. concurrency test)
TestingSessionLocal = SessionLocal

@pytest.fixture(name="db")
def db_fixture():
    """Provides a clean database session for each test."""
    Base.metadata.create_all(bind=engine)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)

@pytest.fixture(name="client")
def client_fixture(db):
    """Provides a TestClient with overridden get_db dependency."""
    def override_get_db():
        try:
            yield db
        finally:
            pass
            
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
