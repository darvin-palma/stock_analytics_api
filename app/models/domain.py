from datetime import date, datetime, timezone
from typing import Optional
from sqlalchemy import String, Float, Integer, Date, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database.postgres import Base

# Helper function to generate a timezone-aware UTC timestamp
def get_utc_now() -> datetime:
    return datetime.now(timezone.utc)

class CompanyProfile(Base):
    __tablename__ = "company_profiles"

    ticker: Mapped[str] = mapped_column(String(10), primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    sector: Mapped[Optional[str]] = mapped_column(String(100))
    industry: Mapped[Optional[str]] = mapped_column(String(100))
    description: Mapped[Optional[str]] = mapped_column(String)
    country: Mapped[Optional[str]] = mapped_column(String(100))
    website: Mapped[Optional[str]] = mapped_column(String(255))
    
    # Updated to use modern, timezone-aware defaults
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), 
        default=get_utc_now, 
        onupdate=get_utc_now
    )

    metrics: Mapped[list["DailyMetrics"]] = relationship(back_populates="profile", cascade="all, delete-orphan")


class DailyMetrics(Base):
    __tablename__ = "daily_metrics"
    __table_args__ = (UniqueConstraint('ticker', 'trading_date', name='_ticker_date_uc'),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    
    ticker: Mapped[str] = mapped_column(
        String(10), 
        ForeignKey("company_profiles.ticker", ondelete="CASCADE", onupdate="CASCADE"), 
        index=True, 
        nullable=False
    )
    trading_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    
    close_price: Mapped[float] = mapped_column(Float, nullable=False)
    volume: Mapped[int] = mapped_column(Integer, nullable=False)
    
    moving_average_50: Mapped[Optional[float]] = mapped_column(Float)
    moving_average_200: Mapped[Optional[float]] = mapped_column(Float)
    volatility_30d: Mapped[Optional[float]] = mapped_column(Float)
    cagr_3yr: Mapped[Optional[float]] = mapped_column(Float)
    sharpe_ratio: Mapped[Optional[float]] = mapped_column(Float)
    max_drawdown: Mapped[Optional[float]] = mapped_column(Float)

    # Updated to use modern, timezone-aware defaults
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), 
        default=get_utc_now, 
        onupdate=get_utc_now
    )

    profile: Mapped["CompanyProfile"] = relationship(back_populates="metrics")

