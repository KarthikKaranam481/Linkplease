import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI

from app.database import Base, engine
from app.routes import webhook, rules, stats, jobs
from app.workers.dm_worker import start_workers, stop_workers

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler()
    ]
)
logger = logging.getLogger("linkplease")

import os

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup tasks
    logger.info("Initializing database tables...")
    Base.metadata.create_all(bind=engine)
    
    is_testing = os.environ.get("TESTING") == "True"
    if not is_testing:
        logger.info("Starting background worker threads...")
        start_workers()
    else:
        logger.info("Skipping background worker threads startup (TESTING=True)")
    
    yield
    
    # Shutdown tasks
    if not is_testing:
        logger.info("Stopping background worker threads...")
        stop_workers()
        logger.info("Application shutdown complete.")

app = FastAPI(
    title="LinkPlease API",
    description="A reliable, event-driven backend to automate comment-to-DM flows.",
    version="1.0.0",
    lifespan=lifespan
)

# Register routers
app.include_router(webhook.router)
app.include_router(rules.router)
app.include_router(stats.router)
app.include_router(jobs.router)

@app.get("/")
@app.get("/health")
def health_check():
    """Health check endpoint to verify service status."""
    return {"status": "ok", "service": "linkplease"}
