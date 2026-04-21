from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="OXOBSERVE_", extra="ignore")

    app_name: str = "0xObserve API"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000", "http://localhost:5173"])
    database_url: str = "postgresql+psycopg://oxobserve:oxobserve@localhost:5432/oxobserve"
    redis_url: str | None = "redis://localhost:6379/0"
    ollama_url: str = "http://localhost:11434"
    stream_channel: str = "oxobserve:events"
    judge_timeout_seconds: float = 30.0
    api_key: str | None = None
    default_trace_limit: int = 25
    max_trace_limit: int = 100
    frontend_origin: str = "http://localhost:3000"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("redis_url", mode="before")
    @classmethod
    def normalize_redis_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None


settings = Settings()
