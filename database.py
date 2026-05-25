import logging
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import declarative_base
from sqlalchemy.event import listens_for
from sqlalchemy.pool import Pool
import config

logger = logging.getLogger(__name__)

# Base class for declarative models
Base = declarative_base()

# Configure SQLite pragmas for performance and concurrency
@listens_for(Pool, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    # Execute the required PRAGMA statements on the SQLite connection.
    try:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
        cursor.execute("PRAGMA busy_timeout=5000;")
        cursor.close()
        logger.info("SQLite PRAGMA parameters initialized: WAL, synchronous=NORMAL, busy_timeout=5000")
    except Exception as e:
        logger.error(f"Error setting SQLite PRAGMA options: {e}")

# Create async engine
# Note: we check if it is a sqlite database before applying pool events
is_sqlite = config.DATABASE_URL.startswith("sqlite")
engine = create_async_engine(config.DATABASE_URL, echo=False)

# Session factory
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False
)

async def init_db():
    """Initializes the database schema."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

# Dependency to get async DB session
async def get_db():
    async with AsyncSessionLocal() as session:
        yield session
