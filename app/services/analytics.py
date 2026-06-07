import numpy as np
import pandas as pd
from datetime import date, datetime, timezone
from typing import List, Dict, Optional
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
import redis.asyncio as aioredis
import json

from app.models.domain import DailyMetrics


class QuantitativeAnalyticsService:
    def __init__(self, pg_session: AsyncSession, redis_client: Optional[aioredis.Redis] = None):
        self.pg_session = pg_session
        self.redis = redis_client

    async def compute_and_sync_stock_metrics(self, ticker: str, risk_free_rate: float = 0.04) -> None:
        """Fetches historical rows from Postgres, computes rolling and historical 

        quant indicators via Pandas, and updates the database records.
        """
        ticker = ticker.upper()

        # 1. Fetch historical closing data from PostgreSQL ordered by date ascending
        stmt = (
            select(DailyMetrics)
            .where(DailyMetrics.ticker == ticker)
            .order_by(DailyMetrics.trading_date.asc())
        )
        result = await self.pg_session.execute(stmt)
        metrics_records = result.scalars().all()

        if len(metrics_records) < 2:
            return  # Not enough transactional points to evaluate volatility or metrics

        # 2. Extract into a clean, addressable Pandas DataFrame
        data = [
            {
                "id": r.id,
                "trading_date": r.trading_date,
                "close_price": r.close_price
            }
            for r in metrics_records
        ]
        df = pd.DataFrame(data)
        df.set_index("trading_date", inplace=True)

        # 3. Vectorized Math Computations via Pandas/NumPy
        
        # Simple Moving Averages (SMA)
        df["sma_50"] = df["close_price"].rolling(window=50, min_periods=1).mean()
        df["sma_200"] = df["close_price"].rolling(window=200, min_periods=1).mean()

        # Volatility: Calculate daily log returns, then take rolling standard deviation (annualized)
        df["daily_return"] = np.log(df["close_price"] / df["close_price"].shift(1))
        # 30-day rolling window, annualized assuming ~252 active trading days a year
        df["vol_30d"] = df["daily_return"].rolling(window=30, min_periods=5).std() * np.sqrt(252)

        # Maximum Drawdown (Peak-to-Trough drop)
        df["rolling_peak"] = df["close_price"].cummax()
        df["drawdown"] = (df["close_price"] - df["rolling_peak"]) / df["rolling_peak"]
        df["max_drawdown"] = df["drawdown"].cummin()

        # Historical CAGR (3-Year equivalent based on available timeline length)
        # Using a precise calendar delta check to find structural annualized compounding
        total_days = (df.index[-1] - df.index[0]).days
        years_elapsed = total_days / 365.25

        if years_elapsed > 0.1:
            # Compounded Annual Growth Rate formula: (End / Start) ** (1 / years) - 1
            total_cagr = (df["close_price"].iloc[-1] / df["close_price"].iloc[0]) ** (1 / years_elapsed) - 1
            df["cagr_3yr"] = total_cagr
            
            # Annualized Sharpe Ratio = (Annualized Return - Risk Free Rate) / Annualized Volatility
            # We calculate overall asset standard deviation over the lifetime window
            total_ann_vol = df["daily_return"].std() * np.sqrt(252)
            if total_ann_vol > 0:
                df["sharpe_ratio"] = (total_cagr - risk_free_rate) / total_ann_vol
            else:
                df["sharpe_ratio"] = None
        else:
            df["cagr_3yr"] = None
            df["sharpe_ratio"] = None

        # 4. Save calculations back to PostgreSQL
        # We loop through our dataframe rows and dispatch focused structural update transactions
        for index, row in df.iterrows():
            record_id = int(row["id"])
            update_stmt = (
                update(DailyMetrics)
                .where(DailyMetrics.id == record_id)
                .values(
                    moving_average_50=None if pd.isna(row["sma_50"]) else float(row["sma_50"]),
                    moving_average_200=None if pd.isna(row["sma_200"]) else float(row["sma_200"]),
                    volatility_30d=None if pd.isna(row["vol_30d"]) else float(row["vol_30d"]),
                    cagr_3yr=None if pd.isna(df["cagr_3yr"].iloc[-1]) else float(df["cagr_3yr"].iloc[-1]),
                    sharpe_ratio=None if pd.isna(df["sharpe_ratio"].iloc[-1]) else float(df["sharpe_ratio"].iloc[-1]),
                    max_drawdown=None if pd.isna(row["max_drawdown"]) else float(row["max_drawdown"]),
                    updated_at=datetime.now(timezone.utc)
                )
            )
            await self.pg_session.execute(update_stmt)

    # --- PORTFOLIO ALLOCATION SIMULATION & BACKTESTING (With Redis Caching) ---

    async def run_portfolio_backtest(self, allocations: Dict[str, float], initial_investment: float) -> dict:
        """Simulates historical rebalancing performance across a blended ticker dictionary.

        Caches evaluations inside Redis to prevent re-running heavy portfolio array lookups.
        """
        # Create a unique sorting hash identifier based on allocations to serve as our Redis cache key
        sorted_alloc = sorted(allocations.items())
        cache_key = f"backtest:{hash(tuple(sorted_alloc))}:{initial_investment}"

        # Try to pull directly from Redis cache if available
        if self.redis:
            cached_data = await self.redis.get(cache_key)
            if cached_data:
                return json.loads(cached_data)

        # 1. Fetch matching prices for all tickers in allocation map
        tickers = list(allocations.keys())
        stmt = (
            select(DailyMetrics)
            .where(DailyMetrics.ticker.in_(tickers))
            .order_by(DailyMetrics.trading_date.asc())
        )
        result = await self.pg_session.execute(stmt)
        records = result.scalars().all()

        # Pivot rows out to a structural calendar dataframe layout where columns are tickers
        records_data = []
        for r in records:
            records_data.append({"date": r.trading_date, "ticker": r.ticker, "price": r.close_price})
        
        if not records_data:
            raise ValueError("No historical asset points available for selected tickers.")

        base_df = pd.DataFrame(records_data)
        # Re-pivot so dates are the row index, and columns are individual pricing metrics
        price_df = base_df.pivot(index="date", columns="ticker", values="price").dropna()

        # 2. Compute normalized asset matrix (daily percentage change shifts)
        returns_df = price_df.pct_change().dropna()
        
        # Calculate daily portfolio performance changes based on configured weights
        weights = np.array([allocations[t] for t in price_df.columns])
        portfolio_daily_returns = returns_df.dot(weights)

        # 3. Simulate continuous cumulative return valuation equity curve
        portfolio_equity_curve = initial_investment * (1 + portfolio_daily_returns).cumprod()
        
        # Insert initial position entry point
        portfolio_values = [{"date": price_df.index[0].isoformat(), "portfolio_value": initial_investment}]
        for date_idx, val in portfolio_equity_curve.items():
            portfolio_values.append({"date": date_idx.isoformat(), "portfolio_value": float(val)})

        # 4. Generate core summary backtest analytics
        final_value = float(portfolio_equity_curve.iloc[-1])
        total_return = (final_value - initial_investment) / initial_investment
        
        # Compute maximum drawdown for portfolio equity sequence
        peak = portfolio_equity_curve.cummax()
        drawdown = (portfolio_equity_curve - peak) / peak
        max_dd = float(drawdown.min())

        # Annualized portfolio return logic
        days = (price_df.index[-1] - price_df.index[0]).days
        ann_return = float((final_value / initial_investment) ** (365.25 / days) - 1) if days > 0 else total_return

        result_payload = {
            "initial_value": initial_investment,
            "final_value": final_value,
            "total_return_pct": total_return * 100,
            "annualized_return_pct": ann_return * 100,
            "max_drawdown_pct": max_dd * 100,
            "performance_history": portfolio_values
        }

        # 5. Commit output metrics payload to Redis cache for 1 hour (3600 seconds)
        if self.redis:
            await self.redis.setex(cache_key, 3600, json.dumps(result_payload))

        return result_payload
