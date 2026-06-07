from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import DeclarativeBase
from app.config.settings import settings

# 1. Create the async engine. 
# echo=True prints out raw SQL statements in your console, helpful for debugging in development!
async_engine = create_async_engine(
    settings.POSTGRES_URL,
    echo=settings.ENVIRONMENT == "development",
    future=True
)

# 2. Setup the async session maker
AsyncSessionLocal = async_sessionmaker(
    bind=async_engine,
    class_=AsyncSession,
    expire_on_commit=False
)

# 3. Base class for defining our SQLAlchemy ORM models later
class Base(DeclarativeBase):
    pass

# 4. Dependency injection function for FastAPI routes
async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI Dependency that yields an async database session context

    and handles automatic cleanup/rollback upon request completion.
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
