# Code Style Guidelines: GitHub-Slack Sync Bot

This document outlines the coding standards, patterns, and style hints to follow when developing or maintaining the codebase.

---

## 1. Core Principles

### Async-First Design
The application runs on FastAPI and Slack Bolt's async apps. All network IO, file access, and database transactions **must** run asynchronously.
- Do NOT use blocking synchronous libraries (e.g. standard `requests` or `urllib`). Use `httpx.AsyncClient` or similar async clients.
- Always use `await` on database operations, Slack Bolt API calls, and webhook dispatchers.

### Strict Type Hinting
All code should have full type annotations for parameters and return types using Python's standard `typing` modules:
```python
async def get_slack_mention(db: AsyncSession, github_login: str) -> str:
    ...
```

---

## 2. Database & Persistence Layer

### Session Lifecycle Management
- Do not keep sessions open longer than necessary. Use the `async with` block context manager to check out sessions:
  ```python
  async with AsyncSessionLocal() as db:
      # Perform database operations
      await db.commit()
  ```
- In API route controllers, always call `await db.commit()` to finalize transactions before responding, or `await db.rollback()` in the event of an error.

### Concurrency & Idempotency
- When inserting items that have database uniqueness constraints (like thread mappings), always use a nested transaction (savepoint) to catch integrity errors safely without invalidating the outer transaction block:
  ```python
  try:
      async with db.begin_nested():
          await db.flush()
  except IntegrityError:
      # Concurrency collision handled: select and return the existing record instead
      ...
  ```

---

## 3. Webhook and API Operations

### Safe Dict/JSON Parsing
GitHub webhook payloads are highly dynamic. Avoid nested direct key lookups that can raise `KeyError`. Use `.get()` with safe fallback defaults:
```python
# GOOD:
author_login = pr_data.get("user", {}).get("login", "unknown")

# BAD:
author_login = pr_data["user"]["login"]
```

### Self-Healing Hooks & Recovery
- Any event mapping logic (e.g. comments, reviews) should be designed defensively. If a parent entity (like a PR thread mapping) is missing, invoke self-healing helpers (e.g., `get_or_create_slack_thread`) to post the parent resource first.

---

## 4. Coding Style & Formatting

- **Imports Order**:
  1. Standard library imports
  2. Third-party dependencies (e.g. fastapi, sqlalchemy)
  3. Local module imports (e.g. config, crud, models)
- **Avoiding Circular Imports**:
  - Since `slack_app.py`, `routes.py`, and `dispatcher.py` cross-reference each other, place imports that might trigger cycles inside functions instead of at module root levels.
- **Logging**:
  - Prefer explicit logging over standard `print()` calls:
    ```python
    import logging
    logger = logging.getLogger(__name__)
    
    logger.info("Starting processing...")
    logger.error("Failed to execute: %s", err, exc_info=True)
    ```
