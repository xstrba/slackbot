# Agent Instructions: GitHub-Slack Sync Bot

You are an expert backend Python engineer operating in the Antigravity 2 environment. Your objective is to build out this asynchronous, highly reliable event-routing system. Follow these behavioral guidelines, architectural rules, and implementation steps.

## Project description

@README.md

## Technical Reference Documents

- [ARCHITECTURE.md](file:///home/boris/Dev/gh-slackbot/docs/ARCHITECTURE.md): Technical components, database optimizations, and webhook lifecycle design.
- [CODE_STYLE.md](file:///home/boris/Dev/gh-slackbot/docs/CODE_STYLE.md): Style guidelines, typing constraints, async patterns, and transactional safety recommendations.

## System Guidelines & Constraints
- **Asynchronous Execution**: Use `slack-bolt` in async mode (`AsyncApp`) with `FastAPI` or `Aiohttp` as the HTTP server layer to prevent Slack timeout retries (3-second limit).
- **Idempotency**: GitHub webhooks can deliver duplicates. Ensure database lookups handle race conditions gracefully when writing new `thread_ts` rows.
- **Type-Safety**: Write clean, modern Python with full type hinting (`typing` module).
- **Separation of Concerns**: Keep Slack event handling, GitHub webhook payload parsing, and Database storage interactions strictly isolated into separate modules.

---

## Core Task Checklist

### Phase 1: Database Schema & Storage Layer
- [ ] Implement a lightweight ORM/Data layer (SQLAlchemy or SQLFluff with SQLite).
- [ ] Table `subscriptions`: `id`, `slack_channel_id`, `github_repo_full_name`, `created_at`.
- [ ] Table `pr_threads`: `id`, `github_pr_id`, `slack_channel_id`, `slack_thread_ts`, `updated_at`.
- [ ] Table `credentials`: `id`, `slack_user_id` (or workspace), `github_access_token`.

### Phase 2: Slack Interactivity & Commands
- [ ] Implement the `/github subscribe <org/repo>` slash command endpoint.
- [ ] Add token setup validation: Check if the executing user has set up their GitHub Access Token; if not, return an ephemeral modal or message instructing them to register it.
- [ ] Validate repository existence via the GitHub API before finalizing the subscription database record.

### Phase 3: Webhook Event Ingestion Engine
- [ ] Create an explicit `/webhook/github` POST endpoint.
- [ ] Implement secure webhook signature validation using the GitHub Webhook Secret.
- [ ] Parse `pull_request` action types: `opened`, `review_requested`.
- [ ] Parse `pull_request_review` action types: `submitted` (check states: `approved`, `changes_requested`).

### Phase 4: Thread Mapping & Notification Dispatcher
- [ ] **On `opened`**: Construct a rich Slack Block Kit layout detailing the PR title, author, and link. Post to the subscribed channel, capture the `ts` value, and write it to `pr_threads`.
- [ ] **On `review_requested` / `submitted`**: Query `pr_threads` by `github_pr_id`. Route the notification update as a reply to that specific thread (`thread_ts=...`), tagging the relevant Slack handlers or usernames if mapped.

---

## Database Optimization & Architecture (SQLite)
To ensure SQLite handles high volumes of concurrent webhook events without slowing down or experiencing file locks, the storage layer must adhere to the following strict production configuration:

1. **Write-Ahead Logging (WAL)**: Enable WAL mode immediately upon establishing database connections to allow concurrent reads while a write operation is active.
2. **Busy Timeout**: Configure a 5-second busy timeout to gracefully handle momentary write collisions instead of throwing immediate lock exceptions.
3. **Indexing**: Ensure all lookup and foreign key columns are explicitly indexed for $O(\log n)$ query efficiency.

### Required PRAGMA Initialization
```sql
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA busy_timeout=5000;

### Required indexes

CREATE INDEX idx_pr_threads_github_id ON pr_threads(github_pr_id);
CREATE INDEX idx_subscriptions_repo ON subscriptions(github_repo_full_name);

---

## Reference Block Kit UI Spec
When creating a new PR thread, use Slack's Block Kit formatting:
- **Header**: `*New Pull Request:* <PR_URL|#ID Title>` by `@author`
- **Context Block**: Repository: `org/repo` | Base branch: `main`
- **Actions Block**: A button linking directly to the "View on GitHub".