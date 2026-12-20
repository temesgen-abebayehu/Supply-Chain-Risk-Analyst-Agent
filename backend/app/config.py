from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    mongodb_uri: str
    mongodb_database: str = "supply_chain_agent"
    scheduler_key: str | None = None
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    google_credentials_file: str = "credentials.json"
    google_token_file: str = "token.json"
    comtrade_api_key: str | None = None
    wits_api_url: str | None = None
    wits_api_key: str | None = None
    external_request_timeout_seconds: int = 20
    signal_cache_minutes: int = 30
    enable_live_signals: bool = True
    auth_secret: str = "change-this-auth-secret"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
