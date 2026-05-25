import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env file if it exists
env_path = Path(__file__).parent / ".env"
if env_path.exists():
    load_dotenv(dotenv_path=env_path)
else:
    load_dotenv()

# App settings
APP_PORT = int(os.environ.get("APP_PORT", 3000))
PUBLIC_URL = os.environ.get("PUBLIC_URL", "").rstrip("/")

# Slack credentials
SLACK_BOT_TOKEN = os.environ.get("SLACK_BOT_TOKEN", "xoxb-dummy")
SLACK_SIGNING_SECRET = os.environ.get("SLACK_SIGNING_SECRET", "dummy-secret")
SLACK_CLIENT_ID = os.environ.get("SLACK_CLIENT_ID", "dummy-client-id")
SLACK_CLIENT_SECRET = os.environ.get("SLACK_CLIENT_SECRET", "dummy-client-secret")



# GitHub credentials
# GITHUB_ACCESS_TOKEN can be a fallback/default token
GITHUB_ACCESS_TOKEN = os.environ.get("GITHUB_ACCESS_TOKEN", "")
GITHUB_WEBHOOK_SECRET = os.environ.get("GITHUB_WEBHOOK_SECRET", "")

# Database settings
_db_url = os.environ.get("DATABASE_URL", "sqlite+aiosqlite:///antigravity_bot.db")
# Convert standard sqlite:/// to sqlite+aiosqlite:/// for async engine support
if _db_url.startswith("sqlite:///"):
    DATABASE_URL = _db_url.replace("sqlite:///", "sqlite+aiosqlite:///", 1)
else:
    DATABASE_URL = _db_url
