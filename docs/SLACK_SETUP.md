# Slack App Workspace Setup Guide (Multi-Workspace OAuth)

This guide explains how to create, configure, and install the GitHub-Slack Sync Bot in one or more Slack Workspaces using the dynamic OAuth flow.

---

## Step 1: Create a Slack App

1. Go to the [Slack App Console](https://api.slack.com/apps) and click **Create New App**.
2. Select **From an app manifest** to configure it quickly.
3. Select the target Slack Workspace.
4. Copy and paste the YAML manifest below into the editor, click **Next**, and then click **Create**.

### Recommended App Manifest (YAML)
```yaml
display_information:
  name: GitHub Sync Bot
  description: Syncs GitHub Pull Request activity into threaded Slack messages.
  background_color: "#1e1e2e"
features:
  bot_user:
    display_name: GitHub Sync Bot
    always_online: false
  slash_commands:
    - command: /github
      url: https://<YOUR_PUBLIC_URL>/slack/events
      description: Manage GitHub repository subscriptions and authorize credentials.
      usage_hint: "subscribe org/repo | unsubscribe [org/repo] | status | map <github-username> <@slack-user> | lsmap | rmmap <github-username> | login"
      should_escape: false
oauth_config:
  redirect_urls:
    - https://<YOUR_PUBLIC_URL>/slack/oauth_redirect
  scopes:
    bot:
      - commands
      - chat:write
      - chat:write.public
      - users:read
settings:
  interactivity:
    is_enabled: true
    request_url: https://<YOUR_PUBLIC_URL>/slack/events
  org_deploy_enabled: false
  socket_mode_enabled: false
  token_rotation_enabled: false
```



> [!IMPORTANT]
> Replace all instances of `https://<YOUR_PUBLIC_URL>` with your server's public URL (e.g., `https://your-ngrok-subdomain.ngrok-free.app` or production domain name) where the FastAPI server is running.

---

## Step 2: Get OAuth and App Credentials

1. On the app configuration page, navigate to **Basic Information**.
2. Scroll down to the **App Credentials** section:
   - Copy the **Client ID** and save it to `.env` as `SLACK_CLIENT_ID`.
   - Copy the **Client Secret** and save it to `.env` as `SLACK_CLIENT_SECRET`.
   - Copy the **Signing Secret** and save it to `.env` as `SLACK_SIGNING_SECRET`.

---

## Step 3: Configure Environment Variables

In the root of the project, create or update your `.env` file:
```env
SLACK_CLIENT_ID=your-slack-client-id
SLACK_CLIENT_SECRET=your-slack-client-secret
SLACK_SIGNING_SECRET=your-slack-signing-secret

GITHUB_ACCESS_TOKEN=your-default-github-token-optional
GITHUB_WEBHOOK_SECRET=your-chosen-github-webhook-secret
PUBLIC_URL=https://your-public-url.ngrok-free.app
APP_PORT=3000
```

---

## Step 4: Run the Bot & Install

1. Start the FastAPI application server:
   ```bash
   source .venv/bin/activate
   python main.py
   ```
2. If running locally, expose your server publicly (e.g. using ngrok):
   ```bash
   ngrok http 3000
   ```
   Ensure your `.env` `PUBLIC_URL` matches your ngrok URL.
3. Open your browser and navigate to:
   ```
   https://<YOUR_PUBLIC_URL>/slack/install
   ```
4. Click **Add to Slack**, select the workspace you wish to sync, and authorize permissions.
5. Once authorized, the bot token is securely exchanged and saved to your SQLite database. You can now use the `/github` commands in that workspace!
