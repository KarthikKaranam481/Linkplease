from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    DATABASE_URL: str = "sqlite:///./linkplease.db"
    PSEUDOGRAM_API_KEY: str = "test_key"
    PSEUDOGRAM_BASE_URL: str = "https://pseudogram-api.onrender.com"
    MAX_SEND_RETRIES: int = 5
    BACKOFF_FACTOR: float = 2.0
    RATE_LIMIT: int = 10
    RATE_WINDOW_SECONDS: int = 60
    VERIFY_SIGNATURES: bool = True

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

settings = Settings()
