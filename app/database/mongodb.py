from motor.motor_asyncio import AsyncIOMotorClient
from app.config.settings import settings

class MongoDBClient:
    def __init__(self):
        self.client: AsyncIOMotorClient = None
        self.db = None

    def connect(self):
        """Initialize the MongoDB client connection."""
        # The MONGODB_URL is loaded automatically from our settings instance
        self.client = AsyncIOMotorClient(settings.MONGODB_URL)
        # Extract the database name from the connection string or default to stock_raw_db
        db_name = settings.MONGODB_URL.split("/")[-1] or "stock_raw_db"
        self.db = self.client[db_name]
        print("Successfully connected to MongoDB.")

    def close(self):
        """Close the MongoDB client connection."""
        if self.client:
            self.client.close()
            print("MongoDB connection closed.")

# Global instance to be managed by FastAPI lifecycle events
mongo_client = MongoDBClient()

def get_mongodb():
    """Dependency helper to get the raw collection database instance."""
    return mongo_client.db
