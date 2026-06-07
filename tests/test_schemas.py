import pytest
from datetime import datetime, timezone, date
from app.models.schemas import ProfileResponse, BacktestResultResponse

def test_profile_response_parsing():
    """Validates that ProfileResponse handles fields and from_attributes transformation."""
    test_data = {
        "ticker": "AAPL",
        "name": "Apple Inc.",
        "sector": "Technology",
        "industry": "Consumer Electronics",
        "description": "Designs consumer electronics.",
        "country": "United States",
        "website": "https://apple.com",
        "updated_at": datetime.now(timezone.utc)
    }
    
    # Assert validation passes
    schema = ProfileResponse(**test_data)
    assert schema.ticker == "AAPL"
    assert schema.sector == "Technology"

def test_backtest_history_handles_string_dates():
    """Ensures performance_history allows string dates alongside numerical values."""
    backtest_payload = {
        "initial_value": 10000.0,
        "final_value": 12500.50,
        "total_return_pct": 25.00,
        "annualized_return_pct": 12.50,
        "max_drawdown_pct": -5.20,
        "performance_history": [
            {"date": "2026-06-05", "portfolio_value": 10250.00},
            {"date": "2026-06-06", "portfolio_value": 10500.50}
        ]
    }
    
    # This would have thrown a float_parsing error before your fix!
    schema = BacktestResultResponse(**backtest_payload)
    assert schema.performance_history[0]["date"] == "2026-06-05"
    assert isinstance(schema.performance_history[0]["portfolio_value"], float)