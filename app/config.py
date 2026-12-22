from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///reviews.db"
    redis_url: str = "redis://127.0.0.1:6379/0"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"


settings = Settings()
