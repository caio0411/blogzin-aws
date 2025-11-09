"""Settings specific to the background worker."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    DATABASE_URL: str = "postgresql+psycopg2://blog_app:blog_pass@postgres:5432/blogdb"
    AWS_REGION: str = "us-east-1"
    AWS_ACCESS_KEY_ID: str = "test"
    AWS_SECRET_ACCESS_KEY: str = "test"
    AWS_ENDPOINT_URL: str | None = "http://localstack:4566"
    AWS_ACCOUNT_ID: str = "000000000000"

    S3_UNPROCESSED_BUCKET: str = "blog-unprocessed"
    S3_PROCESSED_BUCKET: str = "blog-processed"
    PUBLIC_ASSET_BASE_URL: str = "http://localhost:4566/blog-processed"

    SQS_IMAGE_QUEUE_URL: str = "http://localstack:4566/000000000000/blog-image-queue"

    DDB_AUDIT_TABLE: str = "BlogAuditLogs"

    IMAGE_MAX_WIDTH: int = 1280
    IMAGE_MAX_HEIGHT: int = 720


@lru_cache
def get_settings() -> Settings:
    return Settings()

