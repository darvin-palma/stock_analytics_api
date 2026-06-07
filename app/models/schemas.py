from datetime import date, datetime
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, ConfigDict, Field

# --- Core Stock Profiles ---

class ProfileResponse(BaseModel):
    ticker: str
    name: str
    sector: Optional[str] = None
    industry: Optional[str] = None
    description: Optional[str] = None
    country: Optional[str] = None
    website: Optional[str] = None
    updated_at: datetime

    # Kept here so Pydantic can map directly from your SQLAlchemy database object
    model_config = ConfigDict(from_attributes=True)


# --- Analytical Performance Metrics ---

class MetricsResponse(BaseModel):
    ticker: str
    trading_date: date
    close_price: float
    volume: int
    moving_average_50: Optional[float] = None
    moving_average_200: Optional[float] = None
    volatility_30d: Optional[float] = None
    cagr_3yr: Optional[float] = None
    sharpe_ratio: Optional[float] = None
    max_drawdown: Optional[float] = None

    model_config = ConfigDict(from_attributes=True)


# --- Portfolio Analytics inputs/outputs ---

class PortfolioAllocationRequest(BaseModel):
    # Dict map of ticker -> weight (e.g., {"AAPL": 0.4, "MSFT": 0.6})
    allocations: Dict[str, float]
    initial_investment: float = Field(default=10000.0, gt=0)
    risk_free_rate: float = Field(default=0.04, ge=0)

    # Simple validator to make sure the user balances their portfolio weights to 100%
    def check_weights(self) -> "PortfolioAllocationRequest":
        total_weight = sum(self.allocations.values())
        if not (0.99 <= total_weight <= 1.01):
            raise ValueError("Allocation percentages must sum to exactly 1.0")
        return self


class RiskAnalysisResponse(BaseModel):
    portfolio_volatility: float
    portfolio_sharpe: float
    portfolio_max_drawdown: float
    individual_metrics: Dict[str, Dict[str, float]]


class BacktestResultResponse(BaseModel):
    initial_value: float
    final_value: float
    total_return_pct: float
    annualized_return_pct: float
    max_drawdown_pct: float
    # UPDATED: Changed from Dict[str, float] to Dict[str, Any]
    performance_history: List[Dict[str, Any]]  

    model_config = ConfigDict(from_attributes=True)
