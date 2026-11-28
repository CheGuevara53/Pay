from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")

    app_name: str = "Payment Gateway Admin"
    database_url: str
    secret_key: str
    session_cookie_name: str = "pg_admin_session"
    session_ttl_minutes: int = 30
    telegram_bot_token: str = ""
    admin_telegram_id: int = 0
    cookie_secure: bool = True
    rate_refresh_seconds: int = 300


settings = Settings()
