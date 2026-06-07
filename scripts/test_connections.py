import asyncio
import asyncpg
import redis.asyncio as aioredis

from motor.motor_asyncio import AsyncIOMotorClient

import app.models.domain
from app.config.settings import settings
from app.database.postgres import async_engine, Base


async def test_all():
    print("Connecting to databases using settings...")
    
    # 1. Test Mongo
    try:
        mongo_client = AsyncIOMotorClient(settings.MONGODB_URL)
        await mongo_client.admin.command('ping')
        print("✅ MongoDB: Connected successfully!")
    except Exception as e:
        print(f"❌ MongoDB: Failed! Error: {e}")

    # 2. Test Redis
    try:
        redis_client = aioredis.from_url(settings.REDIS_URL)
        await redis_client.ping()
        print("✅ Redis: Connected successfully!")
        await redis_client.close()
    except Exception as e:
        print(f"❌ Redis: Failed! Error: {e}")

    # 3. Test Postgres (Parsing URL to remove asyncpg prefix for standard connection check)
    try:
        pg_url = settings.POSTGRES_URL.replace("postgresql+asyncpg://", "postgresql://")
        conn = await asyncpg.connect(pg_url)
        print("✅ PostgreSQL: Connected successfully!")
        await conn.close()
    except Exception as e:
        print(f"❌ PostgreSQL: Failed! Error: {e}")

    try:
        print("Creating PostgreSQL tables if they do not exist...")
        async with async_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        print("✅ PostgreSQL: Tables verified/created successfully!")
    except Exception as e:
        print(f"❌ PostgreSQL: Schema creation failed! Error: {e}")

if __name__ == "__main__":
    asyncio.run(test_all())
