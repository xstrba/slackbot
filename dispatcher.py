import logging
from sqlalchemy.ext.asyncio import AsyncSession
from slack_bolt.app.async_app import AsyncApp
import crud
from slack_app import app as slack_app

logger = logging.getLogger(__name__)

async def get_slack_mention(db: AsyncSession, github_login: str) -> str:
    """Helper to retrieve Slack mention (<@slack_id>) for a GitHub user, checking mappings and credentials."""
    # 1. Check user mappings table first
    mapping = await crud.get_user_mapping(db, github_login)
    if mapping:
        return f"<@{mapping.slack_user_id}>"
        
    # 2. Check credentials table as fallback
    cred = await crud.get_credential_by_github_username(db, github_login)
    if cred:
        return f"<@{cred.slack_user_id}>"
        
    return f"@{github_login}"


async def get_bot_token(sub) -> str:
    """Resolves the Slack bot token for a subscription, falling back to config if not found."""
    import config
    if hasattr(slack_app, "installation_store") and slack_app.installation_store:
        bot = await slack_app.installation_store.async_find_bot(
            enterprise_id=getattr(sub, "enterprise_id", None),
            team_id=getattr(sub, "team_id", None)
        )
        if bot and bot.bot_token:
            return bot.bot_token
            
    # Fallback to static bot token if configured and valid
    if config.SLACK_BOT_TOKEN and config.SLACK_BOT_TOKEN != "xoxb-dummy":
        return config.SLACK_BOT_TOKEN
        
    raise ValueError(f"No Slack bot token found for workspace context (team_id: {getattr(sub, 'team_id', 'None')})")

async def get_or_create_slack_thread(db: AsyncSession, sub, pr_data: dict, repo_name: str) -> str:
    """
    Retrieves the Slack thread TS for a given PR in the subscription's channel.
    If it doesn't exist, it posts a new parent "New Pull Request" block message,
    saves the mapping in the database, and returns the new thread TS.
    """
    pr_id = str(pr_data.get("id"))
    channel_id = sub.slack_channel_id
    
    # 1. Check if mapping already exists
    thread = await crud.get_pr_thread(db, pr_id, channel_id)
    if thread:
        return thread.slack_thread_ts
        
    # 2. If it does not exist, post the parent PR block message and create mapping
    pr_number = pr_data.get("number")
    pr_title = pr_data.get("title")
    pr_url = pr_data.get("html_url")
    author_login = pr_data.get("user", {}).get("login")
    base_branch = pr_data.get("base", {}).get("ref")
    
    author_mention = await get_slack_mention(db, author_login)
    
    header_text = f"*New Pull Request:* <{pr_url}|#{pr_number} {pr_title}> by {author_mention}"
    context_text = f"Repository: `{repo_name}` | Base branch: `{base_branch}`"
    
    blocks = [
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": header_text
            }
        },
        {
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": context_text
                }
            ]
        },
        {
            "type": "actions",
            "elements": [
                {
                    "type": "button",
                    "text": {
                        "type": "plain_text",
                        "text": "View on GitHub"
                    },
                    "url": pr_url,
                    "action_id": "view_on_github"
                }
            ]
        }
    ]
    
    token = await get_bot_token(sub)
    
    # Check again just in case (due to concurrent webhooks)
    thread = await crud.get_pr_thread(db, pr_id, channel_id)
    if thread:
        return thread.slack_thread_ts
        
    response = await slack_app.client.chat_postMessage(
        token=token,
        channel=channel_id,
        text=f"New Pull Request: #{pr_number} {pr_title} by {author_login}",
        blocks=blocks
    )
    
    if not response.get("ok"):
        raise ValueError(f"Failed to post PR parent message to channel {channel_id}: {response.get('error')}")
        
    thread_ts = response.get("ts")
    new_thread = await crud.get_or_create_pr_thread(db, pr_id, channel_id, thread_ts)
    return new_thread.slack_thread_ts


async def dispatch_github_event(db: AsyncSession, event_type: str, payload: dict) -> None:
    """
    Routes the GitHub webhook event to the appropriate Slack channels or threads.
    """
    if event_type == "pull_request":
        await handle_pull_request_event(db, payload)
    elif event_type == "pull_request_review":
        await handle_pull_request_review_event(db, payload)
    elif event_type == "issue_comment":
        await handle_issue_comment_event(db, payload)
    elif event_type == "pull_request_review_comment":
        await handle_pull_request_review_comment_event(db, payload)
    else:
        logger.debug(f"Unhandled GitHub event type: {event_type}")

async def handle_pull_request_event(db: AsyncSession, payload: dict) -> None:
    action = payload.get("action")
    pr_data = payload.get("pull_request", {})
    repo_data = payload.get("repository", {})
    
    if not pr_data or not repo_data:
        logger.warning("Invalid pull_request event payload: missing pull_request or repository data")
        return
        
    repo_name = repo_data.get("full_name")
    pr_id = str(pr_data.get("id"))
    pr_number = pr_data.get("number")
    pr_title = pr_data.get("title")
    pr_url = pr_data.get("html_url")
    author_login = pr_data.get("user", {}).get("login")
    base_branch = pr_data.get("base", {}).get("ref")
    
    logger.info(f"Processing pull_request action '{action}' for PR #{pr_number} in {repo_name}")
    
    if action == "opened":
        # 1. Look up subscriptions for this repository
        subscriptions = await crud.get_subscriptions_by_repo(db, repo_name)
        if not subscriptions:
            logger.info(f"No subscriptions configured for repository '{repo_name}'")
            return
            
        # 2. Post to each subscribed channel and track thread TS
        for sub in subscriptions:
            channel_id = sub.slack_channel_id
            try:
                thread_ts = await get_or_create_slack_thread(db, sub, pr_data, repo_name)
                logger.info(f"Thread created/resolved in {channel_id} with ts {thread_ts} for PR #{pr_number}")
            except Exception as e:
                logger.error(f"Failed to post PR opened notification to channel {channel_id}: {e}")
                
    elif action == "review_requested":
        # Get requested reviewer (could be a user or a team)
        requested_reviewer = payload.get("requested_reviewer", {})
        if not requested_reviewer:
            # Might be team review request, we can check requested_team
            requested_team = payload.get("requested_team", {})
            reviewer_name = requested_team.get("name", "Unknown Team")
            reviewer_mention = f"Team `{reviewer_name}`"
        else:
            reviewer_login = requested_reviewer.get("login")
            reviewer_mention = await get_slack_mention(db, reviewer_login)
            
        # Find all channel subscriptions mapped to this PR
        subscriptions = await crud.get_subscriptions_by_repo(db, repo_name)
        if not subscriptions:
            logger.info(f"No subscriptions found for repository '{repo_name}' during review_requested")
            return
            
        for sub in subscriptions:
            channel_id = sub.slack_channel_id
            message = f"👀 *Review requested:* {reviewer_mention} has been requested to review this Pull Request."
            try:
                thread_ts = await get_or_create_slack_thread(db, sub, pr_data, repo_name)
                token = await get_bot_token(sub)
                await slack_app.client.chat_postMessage(
                    token=token,
                    channel=channel_id,
                    thread_ts=thread_ts,
                    text=message
                )
                logger.info(f"Posted review request update to thread {thread_ts} in {channel_id}")
            except Exception as e:
                logger.error(f"Failed to post review request to thread in channel {channel_id}: {e}")
                
    elif action == "review_request_removed":
        # Get requested reviewer whose request was removed
        requested_reviewer = payload.get("requested_reviewer", {})
        if not requested_reviewer:
            requested_team = payload.get("requested_team", {})
            reviewer_name = requested_team.get("name", "Unknown Team")
            reviewer_mention = f"Team `{reviewer_name}`"
        else:
            reviewer_login = requested_reviewer.get("login")
            reviewer_mention = await get_slack_mention(db, reviewer_login)
            
        subscriptions = await crud.get_subscriptions_by_repo(db, repo_name)
        if not subscriptions:
            logger.info(f"No subscriptions found for repository '{repo_name}' during review_request_removed")
            return
            
        for sub in subscriptions:
            channel_id = sub.slack_channel_id
            message = f"➖ *Review request removed:* {reviewer_mention}'s request to review this PR was cancelled."
            try:
                thread_ts = await get_or_create_slack_thread(db, sub, pr_data, repo_name)
                token = await get_bot_token(sub)
                await slack_app.client.chat_postMessage(
                    token=token,
                    channel=channel_id,
                    thread_ts=thread_ts,
                    text=message
                )
                logger.info(f"Posted review request removal to thread {thread_ts} in {channel_id}")
            except Exception as e:
                logger.error(f"Failed to post review request removal to thread in channel {channel_id}: {e}")


async def handle_pull_request_review_event(db: AsyncSession, payload: dict) -> None:
    action = payload.get("action")
    review_data = payload.get("review", {})
    pr_data = payload.get("pull_request", {})
    repo_data = payload.get("repository", {})
    
    if not review_data or not pr_data or not repo_data:
        logger.warning("Invalid pull_request_review event payload: missing review, pull_request, or repository data")
        return
        
    action_type = action
    review_state = review_data.get("state", "").lower()
    reviewer_login = review_data.get("user", {}).get("login")
    pr_id = str(pr_data.get("id"))
    pr_number = pr_data.get("number")
    repo_name = repo_data.get("full_name")
    
    # We only parse: submitted (check states: approved, changes_requested)
    # Plus, let's gracefully support commented too.
    if action_type != "submitted":
        return
        
    reviewer_mention = await get_slack_mention(db, reviewer_login)
    review_url = review_data.get("html_url")
    
    if review_state == "approved":
        message = f"✅ *Approved* by {reviewer_mention}"
    elif review_state == "changes_requested":
        message = f"❌ *Changes Requested* by {reviewer_mention}"
    elif review_state == "commented":
        # Clean fallback for general comments
        body_preview = review_data.get("body", "")
        if body_preview:
            # Truncate if long
            if len(body_preview) > 100:
                body_preview = body_preview[:97] + "..."
            message = f"💬 *Commented* by {reviewer_mention}: \"_{body_preview}_\""
        else:
            message = f"💬 *Commented* by {reviewer_mention}"
    else:
        logger.debug(f"Unhandled review state: {review_state}")
        return
        
    # Append link to review if available
    if review_url:
        message += f" (<{review_url}|View review>)"
        
    # Send to all threads corresponding to this PR
    subscriptions = await crud.get_subscriptions_by_repo(db, repo_name)
    if not subscriptions:
        logger.info(f"No subscriptions found for repository '{repo_name}' during review submission")
        return
        
    for sub in subscriptions:
        channel_id = sub.slack_channel_id
        try:
            thread_ts = await get_or_create_slack_thread(db, sub, pr_data, repo_name)
            token = await get_bot_token(sub)
            await slack_app.client.chat_postMessage(
                token=token,
                channel=channel_id,
                thread_ts=thread_ts,
                text=message
            )
            logger.info(f"Posted review update to thread {thread_ts} in {channel_id}")
        except Exception as e:
            logger.error(f"Failed to post review submission to thread in channel {channel_id}: {e}")


async def handle_issue_comment_event(db: AsyncSession, payload: dict) -> None:
    action = payload.get("action")
    if action != "created":
        return
        
    issue_data = payload.get("issue", {})
    if not issue_data.get("pull_request"):
        # issue_comment can trigger on issues; only process if it is a PR
        return
        
    comment_data = payload.get("comment", {})
    repo_data = payload.get("repository", {})
    
    if not comment_data or not repo_data:
        logger.warning("Invalid issue_comment event payload: missing comment or repository data")
        return
        
    repo_name = repo_data.get("full_name")
    commenter_login = comment_data.get("user", {}).get("login")
    comment_url = comment_data.get("html_url")
    body_preview = comment_data.get("body", "")
    
    commenter_mention = await get_slack_mention(db, commenter_login)
    
    if body_preview:
        if len(body_preview) > 100:
            body_preview = body_preview[:97] + "..."
        message = f"💬 *New PR comment* by {commenter_mention}: \"_{body_preview}_\""
    else:
        message = f"💬 *New PR comment* by {commenter_mention}"
        
    if comment_url:
        message += f" (<{comment_url}|View comment>)"
        
    # Reconstruct compatible pr_data since issue_comment has issue info instead of pull_request info
    pr_data = {
        "id": issue_data.get("id"),
        "number": issue_data.get("number"),
        "title": issue_data.get("title"),
        "html_url": issue_data.get("html_url"),
        "user": issue_data.get("user", {}),
        "base": {"ref": "main"}
    }
    
    subscriptions = await crud.get_subscriptions_by_repo(db, repo_name)
    if not subscriptions:
        return
        
    for sub in subscriptions:
        channel_id = sub.slack_channel_id
        try:
            thread_ts = await get_or_create_slack_thread(db, sub, pr_data, repo_name)
            token = await get_bot_token(sub)
            await slack_app.client.chat_postMessage(
                token=token,
                channel=channel_id,
                thread_ts=thread_ts,
                text=message
            )
            logger.info(f"Posted PR comment update to thread {thread_ts} in {channel_id}")
        except Exception as e:
            logger.error(f"Failed to post PR comment to thread in channel {channel_id}: {e}")


async def handle_pull_request_review_comment_event(db: AsyncSession, payload: dict) -> None:
    action = payload.get("action")
    if action != "created":
        return
        
    comment_data = payload.get("comment", {})
    pr_data = payload.get("pull_request", {})
    repo_data = payload.get("repository", {})
    
    if not comment_data or not pr_data or not repo_data:
        logger.warning("Invalid pull_request_review_comment event payload: missing comment, pull_request, or repository data")
        return
        
    repo_name = repo_data.get("full_name")
    commenter_login = comment_data.get("user", {}).get("login")
    comment_url = comment_data.get("html_url")
    body_preview = comment_data.get("body", "")
    path = comment_data.get("path")
    line = comment_data.get("line") or comment_data.get("original_line")
    
    commenter_mention = await get_slack_mention(db, commenter_login)
    
    if body_preview:
        if len(body_preview) > 100:
            body_preview = body_preview[:97] + "..."
        message = f"💬 *New review comment* by {commenter_mention} on `{path}`"
        if line:
            message += f" (line {line})"
        message += f": \"_{body_preview}_\""
    else:
        message = f"💬 *New review comment* by {commenter_mention} on `{path}`"
        
    if comment_url:
        message += f" (<{comment_url}|View comment>)"
        
    subscriptions = await crud.get_subscriptions_by_repo(db, repo_name)
    if not subscriptions:
        return
        
    for sub in subscriptions:
        channel_id = sub.slack_channel_id
        try:
            thread_ts = await get_or_create_slack_thread(db, sub, pr_data, repo_name)
            token = await get_bot_token(sub)
            await slack_app.client.chat_postMessage(
                token=token,
                channel=channel_id,
                thread_ts=thread_ts,
                text=message
            )
            logger.info(f"Posted review comment update to thread {thread_ts} in {channel_id}")
        except Exception as e:
            logger.error(f"Failed to post review comment to thread in channel {channel_id}: {e}")
