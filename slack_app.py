import logging
import re
from slack_bolt.app.async_app import AsyncApp
from slack_bolt.oauth.async_oauth_settings import AsyncOAuthSettings
import config
import crud
from database import AsyncSessionLocal
from github_client import GitHubClient
from installation_store import SQLAlchemyAsyncInstallationStore

logger = logging.getLogger(__name__)

# Initialize AsyncOAuthSettings for multi-workspace installation
oauth_settings = AsyncOAuthSettings(
    client_id=config.SLACK_CLIENT_ID,
    client_secret=config.SLACK_CLIENT_SECRET,
    scopes=["commands", "chat:write", "chat:write.public", "users:read"],
    installation_store=SQLAlchemyAsyncInstallationStore(),
    state_validation_enabled=False
)

# Initialize slack-bolt AsyncApp using oauth_settings
app = AsyncApp(
    signing_secret=config.SLACK_SIGNING_SECRET,
    oauth_settings=oauth_settings
)


gh_client = GitHubClient()

# Regular expression to match owner/repo format
REPO_REGEX = re.compile(r"^[a-zA-Z0-9._-]+/[a-zA-Z0-9._-]+$")

def get_token_modal_view() -> dict:
    """Returns the Slack Block Kit modal configuration for token input."""
    return {
        "type": "modal",
        "callback_id": "github_token_modal_submit",
        "title": {"type": "plain_text", "text": "GitHub Access Token"},
        "submit": {"type": "plain_text", "text": "Save"},
        "close": {"type": "plain_text", "text": "Cancel"},
        "blocks": [
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": "Provide a GitHub Personal Access Token (PAT) with `repo` scopes to subscribe to repositories and automatically map your reviews/PRs."
                }
            },
            {
                "type": "input",
                "block_id": "token_block",
                "element": {
                    "type": "plain_text_input",
                    "action_id": "token_input",
                    "placeholder": {"type": "plain_text", "text": "ghp_xxxxxxxxxxxx or github_pat_xxxxxxxxxxxx"},
                    "focus_on_load": True
                },
                "label": {"type": "plain_text", "text": "Access Token"}
            }
        ]
    }

# --- Event Listeners and Command Handlers ---

@app.action("github_configure_token_btn")
async def handle_configure_token_click(ack, body, client):
    """Handles the configuration button click from ephemeral messages."""
    await ack()
    try:
        await client.views_open(
            trigger_id=body["trigger_id"],
            view=get_token_modal_view()
        )
    except Exception as e:
        logger.error(f"Error opening modal: {e}")

@app.view("github_token_modal_submit")
async def handle_token_modal_submit(ack, body, view, client):
    """Processes GitHub token submission, validates it, and saves credentials."""
    token = view["state"]["values"]["token_block"]["token_input"]["value"].strip()
    slack_user_id = body["user"]["id"]
    
    # Validate token using GitHub Client
    github_username = await gh_client.verify_token(token)
    if not github_username:
        # Return input validation error inside the modal
        await ack(
            response_action="errors",
            errors={"token_block": "Invalid GitHub token. Please verify token permissions and validity."}
        )
        return

    # Valid token: acknowledge and save credentials
    await ack()
    
    async with AsyncSessionLocal() as db:
        try:
            await crud.save_credential(
                db=db,
                slack_user_id=slack_user_id,
                github_access_token=token,
                github_username=github_username
            )
            await db.commit()
        except Exception as e:
            await db.rollback()
            logger.error(f"Failed to save credential for user {slack_user_id}: {e}")
            # Try to send user direct message warning
            try:
                await client.chat_postMessage(
                    channel=slack_user_id,
                    text="❌ Database error while saving your GitHub token. Please try again later."
                )
            except Exception:
                pass
            return
            
    # Send success confirmation to the user
    try:
        await client.chat_postMessage(
            channel=slack_user_id,
            text=f"✅ *GitHub authorization successful!* Linked to GitHub user *{github_username}*. You can now subscribe channels to repositories."
        )
    except Exception as e:
        logger.error(f"Could not send confirmation DM to user {slack_user_id}: {e}")

@app.command("/github")
async def handle_github_command(ack, command, client):
    """
    Handles `/github` slash commands:
    - `/github subscribe owner/repo`
    - `/github login` / `/github token`
    """
    await ack()
    
    text = command.get("text", "").strip()
    channel_id = command["channel_id"]
    user_id = command["user_id"]
    
    if not text:
        await client.chat_postEphemeral(
            channel=channel_id,
            user=user_id,
            text="💡 *Usage:*\n• `/github subscribe <org/repo>`: Subscribe this channel to a repository.\n• `/github unsubscribe [org/repo]`: Unsubscribe from a repository (or all in this channel if omitted).\n• `/github status`: View subscription and authorization status.\n• `/github map <github-username> <@slack-user>`: Map a GitHub username to a Slack user.\n• `/github lsmap`: List all active user mappings.\n• `/github rmmap <github-username>`: Remove mapping for a GitHub username.\n• `/github login`: Authenticate your GitHub account."
        )
        return
        
    parts = text.split()
    subcommand = parts[0].lower()
    
    if subcommand in ["login", "token"]:
        # Open credential configuration modal
        try:
            await client.views_open(
                trigger_id=command["trigger_id"],
                view=get_token_modal_view()
            )
        except Exception as e:
            logger.error(f"Error opening modal from slash command: {e}")
            await client.chat_postEphemeral(
                channel=channel_id,
                user=user_id,
                text="❌ Failed to open token modal. Please try again."
            )
        return
        
    elif subcommand == "unsubscribe":
        # Check if an argument (repository) was passed
        if len(parts) >= 2:
            repo_name = parts[1].strip()
            # Delete specific subscription
            async with AsyncSessionLocal() as db:
                try:
                    deleted = await crud.delete_subscription(db, channel_id, repo_name)
                    await db.commit()
                except Exception as e:
                    await db.rollback()
                    logger.error(f"Error deleting subscription: {e}")
                    await client.chat_postEphemeral(
                        channel=channel_id,
                        user=user_id,
                        text="❌ Database error while removing subscription."
                    )
                    return
            
            if deleted:
                await client.chat_postMessage(
                    channel=channel_id,
                    text=f"🗑️ *Successfully unsubscribed this channel from {repo_name}.*"
                )
            else:
                await client.chat_postEphemeral(
                    channel=channel_id,
                    user=user_id,
                    text=f"⚠️ No active subscription found for `{repo_name}` in this channel."
                )
        else:
            # Delete all subscriptions for the channel
            async with AsyncSessionLocal() as db:
                try:
                    deleted_count = await crud.delete_all_subscriptions_for_channel(db, channel_id)
                    await db.commit()
                except Exception as e:
                    await db.rollback()
                    logger.error(f"Error deleting all subscriptions for channel: {e}")
                    await client.chat_postEphemeral(
                        channel=channel_id,
                        user=user_id,
                        text="❌ Database error while removing all subscriptions."
                    )
                    return
            
            if deleted_count > 0:
                await client.chat_postMessage(
                    channel=channel_id,
                    text=f"🗑️ *Successfully unsubscribed this channel from all repositories ({deleted_count} subscription(s) removed).*"
                )
            else:
                await client.chat_postEphemeral(
                    channel=channel_id,
                    user=user_id,
                    text="⚠️ This channel has no active repository subscriptions."
                )
        return
        
    elif subcommand == "status":
        async with AsyncSessionLocal() as db:
            cred = await crud.get_credential_by_slack_user(db, user_id)
            subscriptions = await crud.get_subscriptions_by_channel(db, channel_id)

        # 1. Determine Auth Status
        token = None
        auth_status = "🔴 *Not Authorized* - You need to connect your GitHub account using `/github login`"
        
        if cred:
            token = cred.github_access_token
            # Verify token
            gh_username = await gh_client.verify_token(token)
            if gh_username:
                auth_status = f"🟢 *Authorized* as GitHub user *{gh_username}*"
            else:
                auth_status = "🔴 *Expired Authorization* - Your GitHub token is invalid or expired. Re-authenticate using `/github login`."
                token = None
        elif config.GITHUB_ACCESS_TOKEN:
            token = config.GITHUB_ACCESS_TOKEN
            # Verify fallback token
            gh_username = await gh_client.verify_token(token)
            if gh_username:
                auth_status = f"🟡 *System Fallback Active* - Authenticated via global bot token (as *{gh_username}*). Connect your account using `/github login` for personalized tags."
            else:
                auth_status = "🔴 *System Fallback Invalid* - The global bot token is configured but invalid."
                token = None

        # 2. Check Subscriptions
        sub_blocks = []
        if subscriptions:
            for sub in subscriptions:
                repo = sub.github_repo_full_name
                # Check access
                if token:
                    accessible = await gh_client.repo_exists(token, repo)
                    access_status = "🟢 *Active*" if accessible else "🔴 *Inaccessible* (Verify permissions/token)"
                else:
                    access_status = "🟡 *Unverified* (Authorization token missing)"
                
                sub_blocks.append(f"• *{repo}* | Status: {access_status}")
            sub_text = "\n".join(sub_blocks)
        else:
            sub_text = "_No active repository subscriptions in this channel._"

        # 3. Send Status Ephemeral Message
        blocks = [
            {
                "type": "header",
                "text": {
                    "type": "plain_text",
                    "text": "📊 GitHub Sync Bot Status",
                    "emoji": True
                }
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Authorization Status:*\n{auth_status}"
                }
            },
            {"type": "divider"},
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Repository Subscriptions in this channel:*\n{sub_text}"
                }
            }
        ]
        
        await client.chat_postEphemeral(
            channel=channel_id,
            user=user_id,
            blocks=blocks
        )
        return
        
    elif subcommand == "map":
        if len(parts) < 3:
            await client.chat_postEphemeral(
                channel=channel_id,
                user=user_id,
                text="❌ Please specify both the GitHub username and mention the Slack user. Example: `/github map andras-k @slack-name`"
            )
            return
            
        gh_user = parts[1].strip()
        slack_mention = parts[2].strip()
        
        target_slack_user_id = None
        
        # 1. Check if it's a Slack mention: <@U123456> or <@U123456|name>
        match = re.match(r"<@([A-Z0-9]+)(?:\|[^>]+)?>", slack_mention)
        if match:
            target_slack_user_id = match.group(1)
        # 2. Check if it's a direct Slack User ID (starts with U or W, followed by 8-11 alphanumeric characters)
        elif re.match(r"^[UW][A-Z0-9]{8,10}$", slack_mention, re.IGNORECASE):
            target_slack_user_id = slack_mention.upper()
        # 3. If it starts with @ or is a plain name, try to resolve via users.list
        else:
            clean_name = slack_mention.lstrip("@").lower()
            try:
                # Retrieve users list from Slack
                response = await client.users_list()
                if response.get("ok"):
                    members = response.get("members", [])
                    for member in members:
                        name = member.get("name", "").lower()
                        real_name = member.get("profile", {}).get("real_name", "").lower()
                        display_name = member.get("profile", {}).get("display_name", "").lower()
                        
                        if clean_name in [name, real_name, display_name]:
                            target_slack_user_id = member.get("id")
                            break
            except Exception as e:
                logger.warning(f"Failed to lookup user via users_list: {e}")
                
        if not target_slack_user_id:
            await client.chat_postEphemeral(
                channel=channel_id,
                user=user_id,
                text=(
                    f"❌ Could not resolve Slack user `{slack_mention}`.\n"
                    "Please either:\n"
                    "• Mention the user using `@` (ensure they are selected from Slack suggestions)\n"
                    "• Provide their direct Slack Member ID (e.g., `U12345678`). You can find this in their Slack profile under 'More' -> 'Copy member ID'."
                )
            )
            return

        
        async with AsyncSessionLocal() as db:
            try:
                await crud.save_user_mapping(db, github_username=gh_user, slack_user_id=target_slack_user_id)
                await db.commit()
            except Exception as e:
                await db.rollback()
                logger.error(f"Error saving user mapping: {e}")
                await client.chat_postEphemeral(
                    channel=channel_id,
                    user=user_id,
                    text="❌ Database error while creating user mapping."
                )
                return
                
        await client.chat_postMessage(
            channel=channel_id,
            text=f"🤝 *Successfully mapped GitHub user '{gh_user}' to Slack user* <@{target_slack_user_id}>."
        )
        return
        
    elif subcommand == "lsmap":
        async with AsyncSessionLocal() as db:
            try:
                mappings = await crud.get_all_user_mappings(db)
            except Exception as e:
                logger.error(f"Error fetching user mappings: {e}")
                await client.chat_postEphemeral(
                    channel=channel_id,
                    user=user_id,
                    text="❌ Database error while retrieving user mappings."
                )
                return

        if mappings:
            lines = [f"• *{m.github_username}* maps to <@{m.slack_user_id}>" for m in mappings]
            message = "📋 *Active GitHub-to-Slack User Mappings:*\n" + "\n".join(lines)
        else:
            message = "📋 No active user mappings found. Use `/github map <github-username> <@slack-user>` to create one."

        await client.chat_postEphemeral(
            channel=channel_id,
            user=user_id,
            text=message
        )
        return

    elif subcommand == "rmmap":
        if len(parts) < 2:
            await client.chat_postEphemeral(
                channel=channel_id,
                user=user_id,
                text="❌ Please specify the GitHub username to unmap. Example: `/github rmmap andras-k`"
            )
            return

        gh_user = parts[1].strip()

        async with AsyncSessionLocal() as db:
            try:
                deleted = await crud.delete_user_mapping(db, github_username=gh_user)
                await db.commit()
            except Exception as e:
                await db.rollback()
                logger.error(f"Error deleting user mapping: {e}")
                await client.chat_postEphemeral(
                    channel=channel_id,
                    user=user_id,
                    text="❌ Database error while deleting user mapping."
                )
                return

        if deleted:
            await client.chat_postMessage(
                channel=channel_id,
                text=f"🗑️ *Successfully removed mapping for GitHub user '{gh_user}'.*"
            )
        else:
            await client.chat_postEphemeral(
                channel=channel_id,
                user=user_id,
                text=f"⚠️ No active mapping found for GitHub user `{gh_user}`."
            )
        return
        
    elif subcommand == "subscribe":




        if len(parts) < 2:
            await client.chat_postEphemeral(
                channel=channel_id,
                user=user_id,
                text="❌ Please specify the repository. Example: `/github subscribe facebook/react`"
            )
            return
            
        repo_name = parts[1].strip()
        if not REPO_REGEX.match(repo_name):
            await client.chat_postEphemeral(
                channel=channel_id,
                user=user_id,
                text=f"❌ Invalid repository format: `{repo_name}`. Please use `owner/repo` (e.g. `facebook/react`)."
            )
            return

        # Check credentials
        async with AsyncSessionLocal() as db:
            cred = await crud.get_credential_by_slack_user(db, user_id)
            
        token = None
        using_fallback = False
        
        if cred:
            token = cred.github_access_token
        elif config.GITHUB_ACCESS_TOKEN:
            token = config.GITHUB_ACCESS_TOKEN
            using_fallback = True
            
        if not token:
            # Prompt user to connect GitHub account
            await client.chat_postEphemeral(
                channel=channel_id,
                user=user_id,
                blocks=[
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": "❌ *GitHub account not connected.* You must configure a GitHub Personal Access Token to manage subscriptions."
                        }
                    },
                    {
                        "type": "actions",
                        "elements": [
                            {
                                "type": "button",
                                "text": {"type": "plain_text", "text": "Configure GitHub Token"},
                                "action_id": "github_configure_token_btn",
                                "style": "primary"
                            }
                        ]
                    }
                ]
            )
            return
            
        # Verify repository exists
        await client.chat_postEphemeral(
            channel=channel_id,
            user=user_id,
            text=f"🔍 Verifying repository `{repo_name}` on GitHub..."
        )
        
        exists = await gh_client.repo_exists(token, repo_name)
        if not exists:
            await client.chat_postEphemeral(
                channel=channel_id,
                user=user_id,
                text=f"❌ Repository `{repo_name}` could not be found or is not accessible. Verify the repo name and your token permissions."
            )
            return

        # Attempt to register webhook on GitHub
        webhook_registered = False
        webhook_msg = ""
        if config.PUBLIC_URL:
            webhook_url = f"{config.PUBLIC_URL}/webhook/github"
            success, webhook_msg = await gh_client.register_webhook(
                token=token,
                repo_full_name=repo_name,
                webhook_url=webhook_url,
                secret=config.GITHUB_WEBHOOK_SECRET
            )
            webhook_registered = success
        else:
            webhook_msg = "⚠️ `PUBLIC_URL` is not set. Webhooks must be manually registered on GitHub pointing to your public endpoint."

        # Save subscription in database
        async with AsyncSessionLocal() as db:
            try:
                await crud.create_subscription(
                    db=db,
                    slack_channel_id=channel_id,
                    github_repo_full_name=repo_name,
                    team_id=command.get("team_id"),
                    enterprise_id=command.get("enterprise_id")
                )
                await db.commit()

            except Exception as e:
                await db.rollback()
                logger.error(f"Error saving subscription to DB: {e}")
                await client.chat_postEphemeral(
                    channel=channel_id,
                    user=user_id,
                    text="❌ Database error while creating subscription. Please try again."
                )
                return

        # Build nice confirmation message
        notice = ""
        if using_fallback:
            notice = "\n_Note: Subscribed using the system fallback token. Link your GitHub account using `/github login` to enable reviewer tags._"
            
        await client.chat_postMessage(
            channel=channel_id,
            text=f"🎉 *Successfully subscribed to {repo_name}!*\nPull Request events will be threaded in this channel.\n• Status: {webhook_msg}{notice}"
        )
        
    else:
        await client.chat_postEphemeral(
            channel=channel_id,
            user=user_id,
            text=f"❌ Unknown subcommand `{subcommand}`. Use `/github subscribe <org/repo>` or `/github login`."
        )
