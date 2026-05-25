import logging
from typing import List, Optional
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError
from models import Credential, Subscription, PRThread, UserMapping

logger = logging.getLogger(__name__)

# --- Credentials ---

async def get_credential_by_slack_user(db: AsyncSession, slack_user_id: str) -> Optional[Credential]:
    """Retrieve credentials for a Slack user."""
    stmt = select(Credential).where(Credential.slack_user_id == slack_user_id)
    result = await db.execute(stmt)
    return result.scalar_one_or_none()

async def get_credential_by_github_username(db: AsyncSession, github_username: str) -> Optional[Credential]:
    """Retrieve credentials by GitHub username (used for reviewer mapping)."""
    stmt = select(Credential).where(Credential.github_username == github_username)
    result = await db.execute(stmt)
    return result.scalar_one_or_none()

async def save_credential(db: AsyncSession, slack_user_id: str, github_access_token: str, github_username: Optional[str] = None) -> Credential:
    """Save or update Slack user's GitHub credentials."""
    stmt = select(Credential).where(Credential.slack_user_id == slack_user_id)
    result = await db.execute(stmt)
    credential = result.scalar_one_or_none()
    
    if credential:
        credential.github_access_token = github_access_token
        if github_username:
            credential.github_username = github_username
    else:
        credential = Credential(
            slack_user_id=slack_user_id,
            github_access_token=github_access_token,
            github_username=github_username
        )
        db.add(credential)
        
    await db.flush()
    return credential


# --- Subscriptions ---

async def get_subscriptions_by_repo(db: AsyncSession, github_repo_full_name: str) -> List[Subscription]:
    """Retrieve all Slack channels subscribed to a GitHub repository."""
    stmt = select(Subscription).where(Subscription.github_repo_full_name == github_repo_full_name)
    result = await db.execute(stmt)
    return list(result.scalars().all())

async def get_subscriptions_by_channel(db: AsyncSession, slack_channel_id: str) -> List[Subscription]:
    """Retrieve all repository subscriptions for a specific Slack channel."""
    stmt = select(Subscription).where(Subscription.slack_channel_id == slack_channel_id)
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def get_subscription(db: AsyncSession, slack_channel_id: str, github_repo_full_name: str) -> Optional[Subscription]:
    """Retrieve a single subscription if it exists."""
    stmt = select(Subscription).where(
        Subscription.slack_channel_id == slack_channel_id,
        Subscription.github_repo_full_name == github_repo_full_name
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()

async def create_subscription(
    db: AsyncSession,
    slack_channel_id: str,
    github_repo_full_name: str,
    team_id: Optional[str] = None,
    enterprise_id: Optional[str] = None
) -> Subscription:
    """Create a new repository subscription for a Slack channel if it doesn't exist."""
    existing = await get_subscription(db, slack_channel_id, github_repo_full_name)
    if existing:
        if team_id and not existing.team_id:
            existing.team_id = team_id
        if enterprise_id and not existing.enterprise_id:
            existing.enterprise_id = enterprise_id
        return existing
        
    subscription = Subscription(
        slack_channel_id=slack_channel_id,
        github_repo_full_name=github_repo_full_name,
        team_id=team_id,
        enterprise_id=enterprise_id
    )
    db.add(subscription)
    await db.flush()
    return subscription


async def delete_subscription(db: AsyncSession, slack_channel_id: str, github_repo_full_name: str) -> bool:
    """Remove a subscription. Returns True if deleted, False otherwise."""
    stmt = delete(Subscription).where(
        Subscription.slack_channel_id == slack_channel_id,
        Subscription.github_repo_full_name == github_repo_full_name
    )
    result = await db.execute(stmt)
    return (result.rowcount or 0) > 0

async def delete_all_subscriptions_for_channel(db: AsyncSession, slack_channel_id: str) -> int:
    """Remove all repository subscriptions for a specific Slack channel. Returns count of deleted rows."""
    stmt = delete(Subscription).where(Subscription.slack_channel_id == slack_channel_id)
    result = await db.execute(stmt)
    return result.rowcount or 0



# --- PR Threads ---

async def get_pr_thread(db: AsyncSession, github_pr_id: str, slack_channel_id: str) -> Optional[PRThread]:
    """Get the mapping of a PR to a Slack thread in a channel."""
    stmt = select(PRThread).where(
        PRThread.github_pr_id == github_pr_id,
        PRThread.slack_channel_id == slack_channel_id
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()

async def get_or_create_pr_thread(db: AsyncSession, github_pr_id: str, slack_channel_id: str, slack_thread_ts: str) -> PRThread:
    """
    Get or create a PR thread mapping. Handles concurrent requests/race conditions 
    by catching IntegrityError (UniqueConstraint violation) and returning the existing thread.
    """
    # 1. Try to select first
    existing = await get_pr_thread(db, github_pr_id, slack_channel_id)
    if existing:
        return existing
        
    # 2. Try to insert
    thread = PRThread(
        github_pr_id=github_pr_id,
        slack_channel_id=slack_channel_id,
        slack_thread_ts=slack_thread_ts
    )
    db.add(thread)
    
    # We use a nested transaction (savepoint) to handle potential IntegrityError 
    # without breaking the outer transaction block.
    try:
        async with db.begin_nested():
            await db.flush()
        return thread
    except IntegrityError:
        # Another worker inserted the row. Rollback nested savepoint and fetch the record.
        logger.info("Concurrency conflict handled during PR thread mapping insertion. Fetching existing row.")
        # Need to query database again
        existing = await get_pr_thread(db, github_pr_id, slack_channel_id)
        if existing:
            return existing
        raise


# --- User Mappings ---

async def get_user_mapping(db: AsyncSession, github_username: str) -> Optional[UserMapping]:
    """Retrieve user mapping for a GitHub username."""
    stmt = select(UserMapping).where(UserMapping.github_username == github_username)
    result = await db.execute(stmt)
    return result.scalar_one_or_none()

async def save_user_mapping(db: AsyncSession, github_username: str, slack_user_id: str) -> UserMapping:
    """Create or update user mapping between GitHub username and Slack user ID."""
    existing = await get_user_mapping(db, github_username)
    if existing:
        existing.slack_user_id = slack_user_id
        await db.flush()
        return existing
        
    mapping = UserMapping(
        github_username=github_username,
        slack_user_id=slack_user_id
    )
    db.add(mapping)
    await db.flush()
    return mapping

async def get_all_user_mappings(db: AsyncSession) -> List[UserMapping]:
    """Retrieve all user mappings."""
    stmt = select(UserMapping)
    result = await db.execute(stmt)
    return list(result.scalars().all())

async def delete_user_mapping(db: AsyncSession, github_username: str) -> bool:
    """Delete user mapping for a GitHub username. Returns True if deleted, False otherwise."""
    stmt = delete(UserMapping).where(UserMapping.github_username == github_username)
    result = await db.execute(stmt)
    return (result.rowcount or 0) > 0


