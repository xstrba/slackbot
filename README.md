# GitHub to Slack Threaded Bot

A Python-based Slack bot that subscribes to GitHub repositories, listens for Pull Request events, and channels updates into dedicated, clean Slack threads per PR.

## Features
- **Token Setup**: Secure workflow for configuring GitHub personal access tokens or OAuth.
- **Slash Command**: `/github subscribe org/repo` pairs a Slack channel with a repository.
- **Threaded PR Tracking**: The opening of a PR creates a parent message; all reviews, approvals, and re-requests live neatly inside that PR's thread.
- **Event Scope**: Dedicated routing for PR creation, reviewer requests, and submitted reviews (approvals, change requests, and comments).

---

## Supported GitHub Webhook Events & Actions

The bot listens for the following GitHub Webhook events and processes actions dynamically:

### 1. `pull_request` Events
- **`opened`**: Spawns a new thread in the subscribed Slack channel with the PR details (title, author link, target branch, and a "View on GitHub" button).
- **`review_requested`**: Posts a threaded reply tagging the requested reviewer (mapped to their Slack user ID if they authorized using `/github login`).
- **`review_request_removed`**: Posts a threaded reply when a review request is cancelled: `➖ Review request removed: @reviewer`


### 2. `pull_request_review` Events
- **`submitted`**: Analyzes the review state and posts a threaded reply:
  - **Approved (state: `approved`)**: Posts a message confirming approval: `✅ Approved by @reviewer`
  - **Changes Requested (state: `changes_requested`)**: Posts a change request warning: `❌ Changes Requested by @reviewer`
  - **Commented (state: `commented`)**: Posts a snippet of the general review comment: `💬 Commented by @reviewer: "_comment text_"`

---


## Tech Stack & Architecture

- **Runtime**: Python 3.11+
- **Framework**: `slack-bolt` (Async engine for low-latency event processing)
- **GitHub Integration**: Webhook payloads + `PyGithub` (for API interactions)
- **Database/State**: SQLite / PostgreSQL (Tracks `repo -> channel` subscriptions and `PR_id -> slack_thread_ts` mappings)

### System Flow
1. **Subscription**: `/github subscribe` -> App verifies repository -> Saves mapping to DB -> Registers/Confirms Webhook.
2. **Ingress**: GitHub triggers a webhook on PR/Review action -> App receives payload.
3. **Routing**: App checks DB for existing `slack_thread_ts` for that PR.
    - *If New*: Posts a parent message to the channel, saves the `ts` token to DB.
    - *If Existing*: Posts an update directly into the thread using the `thread_ts`.

---

## Getting Started

### 1. Environment Configuration
Create a `.env` file in the root directory:
```env
SLACK_BOT_TOKEN=xoxb-your-bot-token
SLACK_SIGNING_SECRET=your-signing-secret
GITHUB_ACCESS_TOKEN=your-default-or-user-token
DATABASE_URL=sqlite:///antigravity_bot.db
APP_PORT=3000

### 2. Installation

python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

### 3. Running the server

python main.py

### 4. Webhook Configuration

Ensure your GitHub Webhook is configured with Content Type application/json and subscribes to:

- [ ] Pull requests

- [ ] Pull request reviews
