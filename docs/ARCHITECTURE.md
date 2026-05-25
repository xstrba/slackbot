# Architecture Reference: GitHub-Slack Sync Bot

This document details the architectural layout, components, data flows, and performance/concurrency design of the GitHub-Slack Sync Bot.

---

## 1. Component Architecture Overview

The application is structured into isolated, decoupled layers to maintain a clean separation of concerns, ensure high concurrency handling, and avoid Slack's 3-second timeout limits:

```
                      +-------------------+
                      |      GitHub       |
                      +---------+---------+
                                | (HMAC Webhooks)
                                v
                      +---------+---------+
                      |   FastAPI Router  |
                      +---------+---------+
                                |
                                v
                      +---------+---------+
                      |     Dispatcher    | <----+
                      +---------+---------+      |
                                |                | (Fetches OAuth Tokens)
                                v                |
+------------------+  +---------+---------+  +---+---------------+
|   Slack App      | <+  Slack API Client |  | SQLite DB Layer   |
| (Slash Commands) |  +-------------------+  | (WAL Mode, Async) |
+------------------+                         +-------------------+
```

### Components:
1. **Core / Entrypoint ([main.py](file:///home/boris/Dev/gh-slackbot/main.py))**: FastAPI application shell containing lifespans for database bootstrap.
2. **Ingress Router ([routes.py](file:///home/boris/Dev/gh-slackbot/routes.py))**: Handles HTTP POST requests for Slack (`/slack/events`), Slack installation/OAuth callbacks, and GitHub webhooks (`/webhook/github`) using cryptographic signature verification (HMAC-SHA256).
3. **Slack App Manager ([slack_app.py](file:///home/boris/Dev/gh-slackbot/slack_app.py))**: Configures Slack-Bolt (`AsyncApp`) with slash commands, interactive buttons, modal layouts, and user/reviewer mappings.
4. **GitHub Client ([github_client.py](file:///home/boris/Dev/gh-slackbot/github_client.py))**: Ephemeral `httpx` async client to perform API validations, register webhooks, and dynamically upgrade existing webhook event lists.
5. **Event Routing Dispatcher ([dispatcher.py](file:///home/boris/Dev/gh-slackbot/dispatcher.py))**: Coordinates mapping GitHub events to specific Slack channels and threads. Features **Self-Healing Threads** (`get_or_create_slack_thread`) to transparently recreate missing Slack thread parent posts.
6. **Data Storage & Models ([models.py](file:///home/boris/Dev/gh-slackbot/models.py), [crud.py](file:///home/boris/Dev/gh-slackbot/crud.py), [database.py](file:///home/boris/Dev/gh-slackbot/database.py))**: Manages persistence via SQLAlchemy with SQLite, utilizing write-ahead logging (WAL) and concurrency safety.
7. **OAuth Installation Store ([installation_store.py](file:///home/boris/Dev/gh-slackbot/installation_store.py))**: Dynamically retrieves and saves multi-workspace authorization tokens.

---

## 2. Webhook Ingress Flow

When GitHub fires a webhook event, the bot executes an async, self-healing routing flow:

```mermaid
sequenceDiagram
    autonumber
    participant GitHub
    participant Router as FastAPI Router (routes.py)
    participant Dispatcher as Dispatcher (dispatcher.py)
    participant DB as SQLite Database
    participant Slack as Slack API (chat.postMessage)

    GitHub->>Router: POST /webhook/github (headers + payload)
    Note over Router: Validates HMAC-SHA256 signature using GITHUB_WEBHOOK_SECRET
    Router->>Dispatcher: dispatch_github_event(event_type, payload)
    
    rect rgb(200, 220, 240)
        Note over Dispatcher: Resolve thread TS (get_or_create_slack_thread)
        Dispatcher->>DB: Check if mapping exists in pr_threads
        alt Thread Mapping Missing (Self-Healing)
            DB-->>Dispatcher: None
            Dispatcher->>Slack: Post Parent PR Block Message
            Slack-->>Dispatcher: OK (ts)
            Dispatcher->>DB: Save mapping (idempotent get_or_create_pr_thread)
        else Thread Mapping Exists
            DB-->>Dispatcher: PRThread (slack_thread_ts)
        end
    end

    Dispatcher->>Slack: Post notification reply (thread_ts=...)
    Slack-->>Dispatcher: OK
    Dispatcher-->>Router: Done
    Router->>GitHub: HTTP 200 OK (Event Processed)
```

---

## 3. SQLite Concurrency & Database Optimization

To ensure the storage layer handles high volumes of concurrent webhook events without causing database locks, the following design rules are applied:

1. **Write-Ahead Logging (WAL)**: `PRAGMA journal_mode=WAL;` is activated immediately on connection. This permits concurrent reads while a write operation is active.
2. **Busy Timeout**: `PRAGMA busy_timeout=5000;` is configured to gracefully block up to 5 seconds during momentarily write collisions instead of throwing immediate lock exceptions.
3. **Normal Synchronous Mode**: `PRAGMA synchronous=NORMAL;` is configured to optimize disk sync behaviors under WAL.
4. **Index Optimizations**: All primary lookup columns are indexed to maintain $O(\log n)$ performance:
   - `idx_pr_threads_github_id` on `pr_threads(github_pr_id)`
   - `idx_subscriptions_repo` on `subscriptions(github_repo_full_name)`
   - Enterprise/Team columns on the installation mapping store.

---

## 4. Key Design Patterns

### Dynamic Multi-Workspace Slack OAuth Store
The bot features dynamic Slack authorization. Installation tokens are retrieved from database mappings dynamically depending on the webhook payload context, allowing a single bot instance to handle multiple Slack workspaces simultaneously.

### Thread Idempotency via Savepoints
To prevent race conditions where concurrent webhooks insert a new thread mapping mapping simultaneously, `crud.py` utilizes **nested savepoints** (`db.begin_nested()`). If a database collision occurs on the unique constraints, the bot rolls back the savepoint, retrieves the first inserted row, and proceeds gracefully.

### User Mapper
GitHub usernames are dynamically matched to Slack user handles using user-managed mapping tables (`/github map`), with fallback checks on authorization credentials, and plain text defaults to ensure Slack notifications never fail.
