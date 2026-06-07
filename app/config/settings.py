from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    PROJECT_NAME: str = "Stock & ETF Analytics API"
    ENVIRONMENT: str = "development"
    
    # Third-Party APIs
    ALPHA_VANTAGE_API_KEY: str
    
    # Database Connection Strings
    MONGODB_URL: str
    POSTGRES_URL: str
    REDIS_URL: str

    # Automatically load from .env file if it exists
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

# Global settings instance
settings = Settings()