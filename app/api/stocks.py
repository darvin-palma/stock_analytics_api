from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from motor.motor_asyncio import AsyncIOMotorDatabase
from typing import List

from app.database.postgres import get_db_session
from app.database.mongodb import get_mongodb
from app.models.schemas import ProfileResponse, MetricsResponse
from app.models.domain import CompanyProfile, DailyMetrics
from app.services.ingestion import DataIngestionService
from app.services.analytics import QuantitativeAnalyticsService
from sqlalchemy import select

router = APIRouter(prefix="/stocks", tags=["Stocks & ETF Metrics"])

@router.get("/{ticker}/profile", response_model=ProfileResponse)
async def get_stock_profile(
    ticker: str,
    db: AsyncSession = Depends(get_db_session),
    mongo: AsyncIOMotorDatabase = Depends(get_mongodb)
):
    """Fetches company summary info. 

    If not present locally, triggers ingestion from yfinance.
    """
    ticker_upper = ticker.upper()
    
    # 1. Attempt to pull from PostgreSQL
    profile = await db.get(CompanyProfile, ticker_upper)
    
    if not profile:
        # 2. Lazy ingestion pipeline if cache-miss occurs
        ingestion_service = DataIngestionService(mongo, db)
        try:
            await ingestion_service.fetch_and_save_raw_profile(ticker_upper)
            profile = await ingestion_service.parse_and_sync_profile(ticker_upper)
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Failed to ingest profile for {ticker_upper}: {str(e)}"
            )
            
    return profile


@router.get("/{ticker}/metrics", response_model=List[MetricsResponse])
async def get_stock_metrics(
    ticker: str,
    db: AsyncSession = Depends(get_db_session),
    mongo: AsyncIOMotorDatabase = Depends(get_mongodb)
):
    """Fetches calculated analytics and historical performance metrics.

    Triggers Alpha Vantage ingestion and vector calculations if data is missing.
    """
    ticker_upper = ticker.upper()
    
    # Check if we have records for this asset
    stmt = select(DailyMetrics).where(DailyMetrics.ticker == ticker_upper).order_by(DailyMetrics.trading_date.desc())
    result = await db.execute(stmt)
    metrics = result.scalars().all()
    
    if not metrics:
        # Ingest pricing and compute analytics if missing
        ingestion_service = DataIngestionService(mongo, db)
        analytics_service = QuantitativeAnalyticsService(db)
        try:
            # 1. ENSURE PROFILE EXISTS FIRST (Fixes the ForeignKeyViolationError)
            profile = await db.get(CompanyProfile, ticker_upper)
            if not profile:
                print(f"Lazy-ingesting company profile for {ticker_upper} before price metrics...")
                await ingestion_service.fetch_and_save_raw_profile(ticker_upper)
                await ingestion_service.parse_and_sync_profile(ticker_upper)

            # 2. Sync pricing from Alpha Vantage
            await ingestion_service.fetch_and_save_raw_history(ticker_upper)
            await ingestion_service.parse_and_sync_history(ticker_upper)
            
            # 3. Execute quantitative matrix conversions
            await analytics_service.compute_and_sync_stock_metrics(ticker_upper)
            
            # Re-fetch computed records
            result = await db.execute(stmt)
            metrics = result.scalars().all()
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Failed processing financial datasets for {ticker_upper}: {str(e)}"
            )
            
    return metrics