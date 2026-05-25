import hmac
import hashlib
import logging
import json
from fastapi import APIRouter, Request, HTTPException, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from slack_bolt.adapter.fastapi.async_handler import AsyncSlackRequestHandler

import config
from database import get_db
from slack_app import app as slack_app
from dispatcher import dispatch_github_event

logger = logging.getLogger(__name__)

router = APIRouter()
slack_handler = AsyncSlackRequestHandler(slack_app)

def verify_github_signature(secret: str, body: bytes, signature_header: str) -> bool:
    """Verifies that the signature in X-Hub-Signature-256 matches the payload hmac."""
    if not signature_header or not signature_header.startswith("sha256="):
        return False
        
    received_sig = signature_header.replace("sha256=", "", 1).strip()
    expected_sig = hmac.new(
        secret.encode("utf-8"),
        body,
        hashlib.sha256
    ).hexdigest()
    
    return hmac.compare_digest(expected_sig, received_sig)

@router.post("/slack/events")
async def handle_slack_events(request: Request):
    """Passes incoming Slack requests (commands, interactive components) to Bolt handler."""
    return await slack_handler.handle(request)

@router.get("/slack/install")
async def handle_slack_install(request: Request):
    """Starts the Slack OAuth installation flow."""
    return await slack_handler.handle(request)

@router.get("/slack/oauth_redirect")
async def handle_slack_oauth_redirect(request: Request):
    """Processes the Slack OAuth redirect callback."""
    return await slack_handler.handle(request)


@router.post("/webhook/github")
async def handle_github_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    """Receives, validates, and processes incoming GitHub Webhook events."""
    event_type = request.headers.get("X-GitHub-Event")
    if not event_type:
        raise HTTPException(status_code=400, detail="Missing X-GitHub-Event header")
        
    signature = request.headers.get("X-Hub-Signature-256")
    
    # Read raw body for signature verification
    body = await request.body()
    
    # Verify signature if secret is configured
    if config.GITHUB_WEBHOOK_SECRET:
        if not signature or not verify_github_signature(config.GITHUB_WEBHOOK_SECRET, body, signature):
            logger.warning("GitHub webhook signature verification failed.")
            raise HTTPException(status_code=401, detail="Invalid webhook signature")
    else:
        logger.warning("GITHUB_WEBHOOK_SECRET is not configured. Webhook signature validation skipped.")
        
    try:
        payload = json.loads(body.decode("utf-8"))
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid JSON body")
        
    # Process event asynchronously (in terms of db/client execution)
    try:
        await dispatch_github_event(db, event_type, payload)
        await db.commit()
    except Exception as e:
        await db.rollback()
        logger.error(f"Error dispatching GitHub event: {e}", exc_info=True)
        # We return a 500 error if dispatcher fails so GitHub registers webhook failure
        raise HTTPException(status_code=500, detail="Internal event dispatch error")
        
    return {"status": "event processed"}

