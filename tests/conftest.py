import os
import pytest
import asyncio
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker
from redis.asyncio import Redis
from dotenv import load_dotenv  # Import load_dotenv

# Load the keys out of your local secret .env file
load_dotenv()

# Check if running in CI (GitHub Actions sets this automatically)
IS_CI = os.getenv("GITHUB_ACTIONS") == "true"

if IS_CI:
    # GitHub Actions container fallback configurations
    DATABASE_URL = "postgresql+asyncpg://postgres:password@localhost:5432/stock_analytics_test_db"
    REDIS_URL = "redis://localhost:6379/0"
else:
    # YOUR LOCAL MACHINE: Pulls directly from your .env variables!
    DATABASE_URL = os.getenv("POSTGRES_URL")
    REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

# 1. Force the event loop to be function-scoped (matches pytest 8/9 default expectations)
@pytest.fixture(scope="function")
def event_loop():
    """Provides a fresh event loop per test function to prevent cross-contamination."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()

# 2. Update engine to function scope so it works cleanly with the event loop
@pytest.fixture(scope="function")
async def test_db_engine():
    """Creates an async engine per test run."""
    engine = create_async_engine(DATABASE_URL, echo=False)
    yield engine
    await engine.dispose()

# 3. Keep database session function-scoped
@pytest.fixture(scope="function")
async def db_session(test_db_engine):
    """Provides a fresh, isolated database session per test case."""
    async_session = sessionmaker(
        test_db_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with async_session() as session:
        yield session

# 4. Keep Redis client function-scoped
@pytest.fixture(scope="function")
async def redis_client():
    """Provides an active async connection to the test Redis instance."""
    client = Redis.from_url(REDIS_URL, decode_responses=True)
    yield client
    await client.aclose()