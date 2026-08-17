from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.pool import StaticPool
from app.config import settings

# For SQLite, check_same_thread needs to be False to support concurrent workers
connect_args = {}
extra_args = {}

if settings.DATABASE_URL.startswith("sqlite"):
    connect_args["check_same_thread"] = False
    # Use StaticPool for in-memory SQLite to share the connection across multiple threads
    if settings.DATABASE_URL in ("sqlite://", "sqlite:///:memory:"):
        extra_args["poolclass"] = StaticPool

engine = create_engine(settings.DATABASE_URL, connect_args=connect_args, **extra_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
