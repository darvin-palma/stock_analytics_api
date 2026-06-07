import redis.asyncio as aioredis
from app.config.settings import settings

class RedisCacheManager:
    def __init__(self):
        self.pool: aioredis.ConnectionPool = None

    def connect(self):
        """Initialize the Redis Connection Pool."""
        self.pool = aioredis.ConnectionPool.from_url(
            settings.REDIS_URL, 
            decode_responses=True # Automatically decodes byte responses to Python strings
        )
        print("Successfully initialized Redis Connection Pool.")

    async def get_client(self) -> aioredis.Redis:
        """Returns an active Redis client from the pool."""
        return aioredis.Redis(connection_pool=self.pool)

    async def close(self):
        """Disconnect and clean up the connection pool."""
        if self.pool:
            await self.pool.disconnect()
            print("Redis Connection Pool closed.")

# Global instance to manage the connection pool lifecycle
redis_cache = RedisCacheManager()

async def get_redis():
    """Dependency helper to fetch a Redis client for caching operations."""
    return await redis_cache.get_client()
