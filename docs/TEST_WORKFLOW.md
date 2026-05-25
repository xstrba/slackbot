# End-to-End Test Workflow Guide

Follow this guide to perform a manual end-to-end verification of the bot's features (Subscription, PR Threads, Review Requests, and Reviews) using a test GitHub repository.

---

## Step 1: Pre-requisites
1. Ensure the bot is running and exposed via a public URL (e.g., ngrok) as described in [SLACK_SETUP.md](file:///home/boris/Dev/gh-slackbot/docs/SLACK_SETUP.md).
2. Install the bot to your Slack Workspace via `https://<YOUR_PUBLIC_URL>/slack/install`.
3. Create a test repository on GitHub (e.g., `your-github-username/test-sync-bot`).

---

## Step 2: Authorize Your GitHub Account in Slack
1. In any Slack channel, type the slash command:
   ```
   /github login
   ```
2. A modal will open. Enter a GitHub Personal Access Token (PAT) with `repo` scopes and click **Save**.
3. The bot will send you a confirmation direct message once it validates and links your GitHub username.

---

## Step 3: Subscribe to the Repository
1. Go to the Slack channel where you want to receive PR updates (e.g., `#dev-alerts`).
2. Run the subscription command:
   ```
   /github subscribe your-github-username/test-sync-bot
   ```
3. The bot will verify the repo, dynamically register the webhook on GitHub, and post a success confirmation message in the channel.

---

## Step 4: Create a Test Pull Request (Thread Initialization)
1. In your GitHub test repository, create a new branch, commit a minor change (e.g., modifying a `README` or dummy file), and push it.
2. Open a new **Pull Request** on GitHub.
3. **Slack Verification**:
   - Verify that the bot immediately posts a new message in the subscribed Slack channel.
   - The message should format using the premium Block Kit UI specifying:
     - Header: `*New Pull Request:* #1 Test PR Title by @your-github-username`
     - Context: `Repository: your-github-username/test-sync-bot | Base branch: main`
     - Button: **View on GitHub**

---

## Step 5: Test Review Requests (Threaded Reply)
1. Go to the Pull Request you just created on GitHub.
2. In the right-hand sidebar, click on **Reviewers** and request a review from a collaborator (or yourself if GitHub allows, or any user).
3. **Slack Verification**:
   - Verify that the bot posts a threaded reply inside the parent PR message.
   - The message should say: `👀 *Review requested:* @reviewer-username has been requested to review this Pull Request.`
   - _Note: If the reviewer has linked their Slack account using `/github login`, their GitHub username will be automatically replaced with their Slack mention (`<@slack-id>`)._

---

## Step 6: Test Review Submissions (Threaded Reply)
1. Log in to GitHub as the reviewer (or ask the collaborator to do so).
2. Go to the Pull Request, click **Files changed**, click **Review changes**, select one of the review states, and submit:
   - **Approve** (with a comment)
   - **Request changes** (with a comment)
3. **Slack Verification**:
   - Verify that the bot posts a threaded reply inside the parent PR message thread.
   - Depending on the action:
     - For Approvals: `✅ *Approved* by @reviewer-username (View review)`
     - For Changes Requested: `❌ *Changes Requested* by @reviewer-username (View review)`
     - For general Comments: `💬 *Commented* by @reviewer-username: "_your comment content_" (View review)`
