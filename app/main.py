from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config.settings import settings
from app.database.mongodb import mongo_client
from app.database.redis_cache import redis_cache
from app.api.stocks import router as stocks_router
from app.api.portfolio import router as portfolio_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Handles application startup and shutdown lifecycle connection events

    for MongoDB, PostgreSQL, and Redis Connection Pools.
    """
    print(f"--- Booting up {settings.PROJECT_NAME} [{settings.ENVIRONMENT}] ---")
    
    # 1. Initialize MongoDB driver connections
    mongo_client.connect()
    
    # 2. Initialize Redis Client Connection Pool
    redis_cache.connect()
    
    # Application is now running and serving requests
    yield
    
    # 3. Shutdown phase: Cleanly release connection pools
    print("--- Shutting down application connections ---")
    mongo_client.close()
    await redis_cache.close()


# Initialize core FastAPI instance with lifespan configuration
app = FastAPI(
    title=settings.PROJECT_NAME,
    description="A high-performance quantitative stock and ETF analytics API engine.",
    version="1.0.0",
    lifespan=lifespan
)

# Configure CORS Middleware (Essential for letting local frontend apps connect)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Adjust this to explicit domains in production environments
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register endpoints from our service routers
app.include_router(stocks_router)
app.include_router(portfolio_router)


@app.get("/", tags=["Health Diagnostics"])
async def root_health_check():
    """Simple root endpoint to verify the server status."""
    return {
        "status": "healthy",
        "project": settings.PROJECT_NAME,
        "environment": settings.ENVIRONMENT
    }
