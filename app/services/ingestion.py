import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, date, timezone
import requests
import yfinance as yf
from motor.motor_asyncio import AsyncIOMotorDatabase
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.dialects.postgresql import insert

from app.config.settings import settings
from app.models.domain import CompanyProfile, DailyMetrics

# Thread pool executor to run blocking synchronous network clients (like yfinance or requests)
# without freezing the asynchronous event loop.
executor = ThreadPoolExecutor(max_workers=5)

class DataIngestionService:
    def __init__(self, mongo_db: AsyncIOMotorDatabase, pg_session: AsyncSession):
        self.mongo_db = mongo_db
        self.pg_session = pg_session

    # --- RAW LAYER INGESTION (MongoDB) ---

    async def fetch_and_save_raw_profile(self, ticker: str) -> dict:
        """Fetches profile data from yfinance synchronously via a thread pool, 

        saves the raw response to MongoDB, and returns it.
        """
        ticker = ticker.upper()
        
        def _fetch_yf():
            ticker_obj = yf.Ticker(ticker)
            print(ticker)
            return ticker_obj.info

        # Run the blocking yfinance network call inside the thread pool
        raw_info = await asyncio.get_event_loop().run_in_executor(executor, _fetch_yf)
        
        if not raw_info or "longName" not in raw_info:
            raise ValueError(f"No valid company profile found on yfinance for ticker: {ticker}")

        # Inject metadata for tracking tracking
        raw_info["_id"] = f"profile_{ticker}"  # Unique key for simple overwriting in Mongo
        raw_info["fetched_at"] = datetime.now(timezone.utc).isoformat()
        raw_info["ticker_symbol"] = ticker

        # Save or update raw payload in MongoDB
        collection = self.mongo_db["raw_company_profiles"]
        await collection.replace_one({"_id": raw_info["_id"]}, raw_info, upsert=True)
        return raw_info

    async def fetch_and_save_raw_history(self, ticker: str) -> dict:
        """Fetches daily historical price data from Alpha Vantage,

        saves the raw JSON object to MongoDB, and returns it.
        """
        ticker = ticker.upper()
        url = "https://www.alphavantage.co/query"
        params = {
            "function": "TIME_SERIES_DAILY",
            "symbol": ticker,
            "outputsize": "compact",  # 'compact' gets last 100 days; use 'full' for up to 20 years
            "apikey": settings.ALPHA_VANTAGE_API_KEY
        }

        def _fetch_av():
            response = requests.get(url, params=params, timeout=10)
            return response.json()

        raw_data = await asyncio.get_event_loop().run_in_executor(executor, _fetch_av)

        # Basic error check on Alpha Vantage responses
        if "Time Series (Daily)" not in raw_data:
            # Handle API rate limiting or invalid ticker signatures
            error_msg = raw_data.get("Note") or raw_data.get("Error Message") or "Unknown Alpha Vantage Error"
            raise ValueError(f"Alpha Vantage fetch failed for {ticker}: {error_msg}")

        raw_data["_id"] = f"history_{ticker}"
        raw_data["fetched_at"] = datetime.now(timezone.utc).isoformat()
        raw_data["ticker_symbol"] = ticker

        collection = self.mongo_db["raw_daily_history"]
        await collection.replace_one({"_id": raw_data["_id"]}, raw_data, upsert=True)
        return raw_data

    # --- RELATIONAL STRUCTURING LAYER (PostgreSQL) ---

    async def parse_and_sync_profile(self, ticker: str) -> CompanyProfile:
        """Reads raw profile data from MongoDB, maps it to our structured 

        SQLAlchemy definition, and upserts it into PostgreSQL.
        """
        ticker = ticker.upper()
        collection = self.mongo_db["raw_company_profiles"]
        raw_info = await collection.find_one({"_id": f"profile_{ticker}"})

        if not raw_info:
            # Fallback to direct fetch if MongoDB layer is empty
            raw_info = await self.fetch_and_save_raw_profile(ticker)

        # Map raw yfinance payload keys safely to our Postgres schema fields
        profile_data = {
            "ticker": ticker,
            "name": raw_info.get("longName") or raw_info.get("shortName", ticker),
            "sector": raw_info.get("sector"),
            "industry": raw_info.get("industry"),
            "description": raw_info.get("longBusinessSummary"),
            "country": raw_info.get("country"),
            "website": raw_info.get("website"),
            "updated_at": datetime.now(timezone.utc)
        }

        # Build clean Postgres Upsert execution (ON CONFLICT DO UPDATE)
        stmt = insert(CompanyProfile).values(**profile_data)
        stmt = stmt.on_conflict_do_update(
            index_elements=["ticker"],
            set_={k: v for k, v in profile_data.items() if k != "ticker"}
        )

        await self.pg_session.execute(stmt)
        # Fetch and return the newly tracked database profile record
        return await self.pg_session.get(CompanyProfile, ticker)

    async def parse_and_sync_history(self, ticker: str):
        """Reads raw pricing history from MongoDB, parses the dates and numbers,

        and updates daily pricing references inside PostgreSQL.
        """
        ticker = ticker.upper()
        collection = self.mongo_db["raw_daily_history"]
        raw_data = await collection.find_one({"_id": f"history_{ticker}"})

        if not raw_data:
            raw_data = await self.fetch_and_save_raw_history(ticker)

        time_series = raw_data.get("Time Series (Daily)", {})
        
        # Parse the raw alpha vantage formatting out to numeric records
        for date_str, metrics in time_series.items():
            trading_date = date.fromisoformat(date_str)
            
            # Alpha Vantage keys are structured as "1. open", "4. close", etc.
            metrics_data = {
                "ticker": ticker,
                "trading_date": trading_date,
                "close_price": float(metrics.get("4. close", 0)),
                "volume": int(metrics.get("5. volume", 0)),
                "updated_at": datetime.now(timezone.utc)
            }

            # Build per-row transactional upsert statement
            stmt = insert(DailyMetrics).values(**metrics_data)
            stmt = stmt.on_conflict_do_update(
                index_elements=["ticker", "trading_date"], # Requires composite unique index or keys
                set_={
                    "close_price": metrics_data["close_price"],
                    "volume": metrics_data["volume"],
                    "updated_at": metrics_data["updated_at"]
                }
            )
            await self.pg_session.execute(stmt)
