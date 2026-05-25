import logging
from contextlib import asynccontextmanager
import uvicorn
from fastapi import FastAPI

import config
from database import init_db
from routes import router

# Set up logging configuration
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("main")

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Initialize SQLite database on startup
    logger.info("Initializing database tables on startup...")
    try:
        await init_db()
        logger.info("Database tables initialized successfully.")
    except Exception as e:
        logger.critical(f"Failed to initialize database tables: {e}", exc_info=True)
        raise e
    yield

app = FastAPI(
    title="GitHub to Slack Sync Bot",
    description="Asynchronously maps GitHub PR activities to threaded Slack notifications",
    version="1.0.0",
    lifespan=lifespan
)

# Include Slack & GitHub routes
app.include_router(router)

@app.get("/healthz")
async def health_check():
    """Simple healthcheck endpoint."""
    return {"status": "ok", "app": "gh-slack-sync-bot"}

if __name__ == "__main__":
    logger.info(f"Starting server on port {config.APP_PORT}...")
    uvicorn.run("main:app", host="0.0.0.0", port=config.APP_PORT, log_level="info")
