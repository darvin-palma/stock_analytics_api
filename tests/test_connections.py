import pytest
from sqlalchemy import text

@pytest.mark.asyncio
async def test_postgres_connection(db_session):
    """Verifies that the test pipeline can execute simple queries against PostgreSQL."""
    result = await db_session.execute(text("SELECT 1;"))
    value = result.scalar()
    assert value == 1

@pytest.mark.asyncio
async def test_redis_connection(redis_client):
    """Verifies that key-value storage and communication works on the Redis instance."""
    await redis_client.set("pipeline_status", "healthy", ex=10)
    status = await redis_client.get("pipeline_status")
    assert status == "healthy"
