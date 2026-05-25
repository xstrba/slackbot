import logging
from typing import Optional, Tuple
import httpx

logger = logging.getLogger(__name__)

class GitHubClient:
    def __init__(self):
        # We reuse a single client session if desired, but we can also use an ephemeral or shared client.
        pass

    async def _get_headers(self, token: str) -> dict:
        return {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "gh-slack-sync-bot"
        }

    async def verify_token(self, token: str) -> Optional[str]:
        """
        Verify the GitHub access token.
        Returns the username (login) if valid, or None if invalid.
        """
        headers = await self._get_headers(token)
        async with httpx.AsyncClient() as client:
            try:
                response = await client.get("https://api.github.com/user", headers=headers)
                if response.status_code == 200:
                    data = response.json()
                    return data.get("login")
                else:
                    logger.warning(f"Token verification failed with status {response.status_code}: {response.text}")
                    return None
            except Exception as e:
                logger.error(f"Error connecting to GitHub for token verification: {e}")
                return None

    async def repo_exists(self, token: str, repo_full_name: str) -> bool:
        """
        Verify if a repository exists and is accessible with the provided token.
        """
        headers = await self._get_headers(token)
        async with httpx.AsyncClient() as client:
            try:
                response = await client.get(f"https://api.github.com/repos/{repo_full_name}", headers=headers)
                if response.status_code == 200:
                    return True
                else:
                    logger.warning(f"Repository verification for '{repo_full_name}' returned status {response.status_code}")
                    return False
            except Exception as e:
                logger.error(f"Error checking repository existence: {e}")
                return False

    async def register_webhook(self, token: str, repo_full_name: str, webhook_url: str, secret: str) -> Tuple[bool, str]:
        """
        Registers a repository webhook on GitHub for pull_request and pull_request_review events.
        Returns (success_boolean, status_message).
        """
        if not webhook_url:
            return False, "Skipped: PUBLIC_URL not configured. Webhook must be added manually."

        headers = await self._get_headers(token)
        payload = {
            "name": "web",
            "active": True,
            "events": ["pull_request", "pull_request_review", "issue_comment", "pull_request_review_comment"],
            "config": {
                "url": webhook_url,
                "content_type": "json",
                "secret": secret
            }
        }

        async with httpx.AsyncClient() as client:
            try:
                url = f"https://api.github.com/repos/{repo_full_name}/hooks"
                response = await client.post(url, headers=headers, json=payload)
                
                if response.status_code == 201:
                    logger.info(f"Successfully registered webhook for {repo_full_name}")
                    return True, "Webhook successfully registered on GitHub."
                elif response.status_code == 422:
                    # Often happens if a webhook with the same configuration already exists
                    resp_json = response.json()
                    errors = resp_json.get("errors", [])
                    message = resp_json.get("message", "")
                    
                    is_already_exists = any("already exists" in err.get("message", "") for err in errors) or "already exists" in message
                    if is_already_exists:
                        logger.info(f"Webhook already exists for {repo_full_name}. Checking if events list needs update...")
                        try:
                            # Fetch existing webhooks to find the matching one
                            list_url = f"https://api.github.com/repos/{repo_full_name}/hooks"
                            list_resp = await client.get(list_url, headers=headers)
                            if list_resp.status_code == 200:
                                hooks = list_resp.json()
                                matching_hook = None
                                for hook in hooks:
                                    hook_config = hook.get("config", {})
                                    if hook_config.get("url") == webhook_url:
                                        matching_hook = hook
                                        break
                                
                                if matching_hook:
                                    hook_id = matching_hook["id"]
                                    existing_events = set(matching_hook.get("events", []))
                                    target_events = set(["pull_request", "pull_request_review", "issue_comment", "pull_request_review_comment"])
                                    
                                    if target_events.issubset(existing_events):
                                        logger.info(f"Webhook already configured with correct events for {repo_full_name}")
                                        return True, "Webhook already registered with correct events."
                                    
                                    # Update/patch the webhook with the combined list of events
                                    union_events = list(target_events.union(existing_events))
                                    patch_payload = {
                                        "events": union_events,
                                        "config": {
                                            "url": webhook_url,
                                            "content_type": "json",
                                            "secret": secret
                                        }
                                    }
                                    patch_url = f"https://api.github.com/repos/{repo_full_name}/hooks/{hook_id}"
                                    patch_resp = await client.patch(patch_url, headers=headers, json=patch_payload)
                                    if patch_resp.status_code == 200:
                                        logger.info(f"Successfully updated webhook events for {repo_full_name}")
                                        return True, "Webhook events successfully updated on GitHub."
                                    else:
                                        logger.warning(f"Failed to update webhook events (status {patch_resp.status_code}): {patch_resp.text}")
                        except Exception as e:
                            logger.error(f"Error checking/updating existing webhook: {e}")
                            
                        return True, "Webhook is already registered."
                    
                    error_msg = f"Webhook creation failed: {message}"
                    logger.warning(f"{error_msg} details: {errors}")
                    return False, error_msg
                else:
                    error_msg = f"Failed to register webhook (status {response.status_code}): {response.text}"
                    logger.warning(error_msg)
                    return False, error_msg
            except Exception as e:
                error_msg = f"Exception occurred while registering webhook: {str(e)}"
                logger.error(error_msg)
                return False, error_msg
