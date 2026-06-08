from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.postgres import get_db_session
from app.database.mongodb import get_mongodb
from app.models.schemas import ProfileResponse, MetricsResponse
from app.models.domain import CompanyProfile, DailyMetrics
from app.services.ingestion import DataIngestionService
from app.services.analytics import QuantitativeAnalyticsService


router = APIRouter(prefix="/stocks", tags=["Stocks & ETF Metrics"])

@router.get("/{ticker}/profile", response_model=ProfileResponse)
async def get_stock_profile(
    ticker: str,
    db: AsyncSession = Depends(get_db_session),
    mongo: AsyncIOMotorDatabase = Depends(get_mongodb)
):
    """
    Fetches company summary info. 
    If not present locally, triggers ingestion from yfinance.
    """
    ticker_upper = ticker.upper()
    
    # Pull CompanyProfile from PostgreSQL
    profile = await db.get(CompanyProfile, ticker_upper)
    
    if not profile:
        # If no profile exists, attempt to ingest from yfinance and re-query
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
    """
    Fetches calculated analytics and historical performance metrics.
    Triggers Alpha Vantage ingestion and vector calculations if data is missing.
    """
    ticker_upper = ticker.upper()
    
    # Check for records for the ticker
    stmt = select(DailyMetrics).where(DailyMetrics.ticker == ticker_upper).order_by(DailyMetrics.trading_date.desc())
    result = await db.execute(stmt)
    metrics = result.scalars().all()
    
    if not metrics:
        # Ingest pricing and compute analytics if missing
        ingestion_service = DataIngestionService(mongo, db)
        analytics_service = QuantitativeAnalyticsService(db)
        try:
            profile = await db.get(CompanyProfile, ticker_upper)
            if not profile:
                # Ingest profile from yfinance if missing
                await ingestion_service.fetch_and_save_raw_profile(ticker_upper)
                await ingestion_service.parse_and_sync_profile(ticker_upper)

            # Sync pricing from Alpha Vantage
            await ingestion_service.fetch_and_save_raw_history(ticker_upper)
            await ingestion_service.parse_and_sync_history(ticker_upper)
            
            # Compute and sync analytics metrics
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
