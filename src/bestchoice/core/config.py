from typing import Annotated

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "BestChoice PC Backend v2"
    app_env: str = "development"
    log_level: str = "INFO"
    database_url: str = "postgresql+asyncpg://bestchoice:bestchoice@localhost:5432/bestchoice"
    cors_origins: Annotated[list[str], NoDecode] = [
        "http://localhost:3000",
        "http://localhost:5173",
    ]
    admin_api_key: str = "dev-admin-key-change-me"
    rate_limit_default: str = "100/minute"
    business_timezone: str = "America/Sao_Paulo"

    openrouter_api_key: str = ""
    openrouter_model: str = "google/gemini-2.0-flash-001"
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_daily_budget_calls: int = 200
    cloakbrowser_api_key: str = ""
    cloakbrowser_license_key: str = ""

    telegram_api_id: int | None = None
    telegram_api_hash: str = ""
    telegram_default_channel: str = "@pcbuildwizard"
    telegram_session_path: str = "./telegram.session"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("telegram_api_id", mode="before")
    @classmethod
    def parse_empty_int(cls, value: object) -> object:
        if value == "":
            return None
        return value


settings = Settings()
