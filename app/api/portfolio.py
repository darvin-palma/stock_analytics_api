from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
import redis.asyncio as aioredis
import numpy as np
import pandas as pd
from sqlalchemy import select

from app.database.postgres import get_db_session
from app.database.redis_cache import get_redis
from app.models.schemas import PortfolioAllocationRequest, RiskAnalysisResponse, BacktestResultResponse
from app.models.domain import DailyMetrics
from app.services.analytics import QuantitativeAnalyticsService

router = APIRouter(prefix="/portfolio", tags=["Portfolio Analytics"])

@router.post("/risk", response_model=RiskAnalysisResponse)
async def analyze_portfolio_risk(
    request: PortfolioAllocationRequest,
    db: AsyncSession = Depends(get_db_session)
):
    """Computes blended portfolio variance, volatility, and historical Sharpe ratios

    across customized ticker weight schemas.
    """
    # Enforce Pydantic validation wrapper manually
    request.check_weights()
    tickers = list(request.allocations.keys())
    
    # Fetch historical pricing to calculate covariance matrix
    stmt = select(DailyMetrics).where(DailyMetrics.ticker.in_(tickers)).order_by(DailyMetrics.trading_date.asc())
    result = await db.execute(stmt)
    records = result.scalars().all()
    
    if not records:
        raise HTTPException(status_code=400, detail="No metric histories found for provided allocation tickers.")
        
    # Restructure database points into an addressable returns matrix
    df_list = [{"date": r.trading_date, "ticker": r.ticker, "price": r.close_price} for r in records]
    base_df = pd.DataFrame(df_list)
    price_df = base_df.pivot(index="date", columns="ticker", values="price").dropna()
    
    returns_df = price_df.pct_change().dropna()
    
    # Portfolio Math via NumPy Vector Operations
    weights = np.array([request.allocations[t] for t in price_df.columns])
    
    # Annualized covariance matrix (252 trading days)
    cov_matrix = returns_df.cov() * 252
    portfolio_variance = np.dot(weights.T, np.dot(cov_matrix, weights))
    portfolio_volatility = np.sqrt(portfolio_variance)
    
    # Compile individual performance benchmarks for comparison mapping
    individual_metrics = {}
    for t in price_df.columns:
        latest_stmt = select(DailyMetrics).where(DailyMetrics.ticker == t).order_by(DailyMetrics.trading_date.desc()).limit(1)
        latest_res = await db.execute(latest_stmt)
        latest_metric = latest_res.scalar_one_or_none()
        
        individual_metrics[t] = {
            "volatility_30d": latest_metric.volatility_30d if latest_metric else 0.0,
            "sharpe_ratio": latest_metric.sharpe_ratio if latest_metric else 0.0,
            "max_drawdown": latest_metric.max_drawdown if latest_metric else 0.0
        }
        
    # Approximate annualized portfolio return for simple portfolio Sharpe calculation
    ind_sharpes = [individual_metrics[t]["sharpe_ratio"] for t in price_df.columns]
    portfolio_sharpe = float(np.dot(weights, np.nan_to_num(ind_sharpes)))

    return {
        "portfolio_volatility": float(portfolio_volatility),
        "portfolio_sharpe": portfolio_sharpe,
        "portfolio_max_drawdown": min([individual_metrics[t]["max_drawdown"] for t in price_df.columns]),
        "individual_metrics": individual_metrics
    }


@router.post("/backtest", response_model=BacktestResultResponse)
async def backtest_portfolio(
    request: PortfolioAllocationRequest,
    db: AsyncSession = Depends(get_db_session),
    redis: aioredis.Redis = Depends(get_redis)
):
    """Simulates multi-asset historical performance, tracking compounded growth

    and daily equity value sequences. Caches evaluation structures via Redis.
    """
    request.check_weights()
    analytics_service = QuantitativeAnalyticsService(db, redis)
    
    try:
        results = await analytics_service.run_portfolio_backtest(
            allocations=request.allocations,
            initial_investment=request.initial_investment
        )
        return results
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
