from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: Literal["development", "production"] = "development"
    database_url: str = Field(..., min_length=1)
    database_url_pooled: str = Field(..., min_length=1)
    redis_url: str | None = None
    upstash_redis_rest_url: str | None = None
    upstash_redis_rest_token: str | None = None
    exam_hmac_secret: str = Field(..., min_length=32)
    admin_jwt_secret: str = Field(..., min_length=32)
    cron_secret: str = Field(..., min_length=32)
    allowed_origins: str = Field(..., min_length=1)
    cdn_upload_token: str | None = None
    cdn_base_url: str | None = None
    gemini_api_key: str | None = None

    @field_validator("database_url", "database_url_pooled")
    @classmethod
    def validate_postgres_url(cls, value: str) -> str:
        if not value.startswith(("postgresql://", "postgres://")):
            raise ValueError("must be a postgresql:// URL")
        return value

    @field_validator("redis_url")
    @classmethod
    def validate_redis_url(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith(("redis://", "rediss://")):
            raise ValueError("must be a redis:// or rediss:// URL")
        return value

    @field_validator("upstash_redis_rest_url")
    @classmethod
    def validate_upstash_url(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith("https://"):
            raise ValueError("must be an https:// URL")
        return value

    @model_validator(mode="after")
    def validate_redis_backend(self) -> "Settings":
        if self.environment == "production":
            if not (self.upstash_redis_rest_url and self.upstash_redis_rest_token):
                raise ValueError(
                    "production requires UPSTASH_REDIS_REST_URL and UPSTASH_REDIS_REST_TOKEN"
                )
        elif not self.redis_url:
            raise ValueError("development requires REDIS_URL")
        return self

    @property
    def allowed_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]


settings = Settings()
