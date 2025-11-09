"""Application configuration using Pydantic settings."""

from functools import lru_cache
from typing import List

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central configuration for the backend service."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    APP_NAME: str = "Local AWS Blog API"
    LOG_LEVEL: str = "INFO"

    DATABASE_URL: str = (
        "postgresql+psycopg2://blog_app:blog_pass@postgres:5432/blogdb"
    )

    AWS_REGION: str = "us-east-1"
    AWS_ACCESS_KEY_ID: str = "test"
    AWS_SECRET_ACCESS_KEY: str = "test"
    AWS_ENDPOINT_URL: str | None = "http://localstack:4566"
    AWS_ACCOUNT_ID: str = "000000000000"

    S3_UNPROCESSED_BUCKET: str = "blog-unprocessed"
    S3_PROCESSED_BUCKET: str = "blog-processed"
    PUBLIC_ASSET_BASE_URL: str = "http://localhost:4566/blog-processed"

    SNS_IMAGE_TOPIC_NAME: str = "blog-image-topic"
    SNS_AUDIT_TOPIC_NAME: str = "blog-audit-topic"
    SNS_IMAGE_TOPIC_ARN: str | None = None
    SNS_AUDIT_TOPIC_ARN: str | None = None

    SQS_IMAGE_QUEUE_NAME: str = "blog-image-queue"
    SQS_AUDIT_QUEUE_NAME: str = "blog-audit-queue"
    SQS_IMAGE_QUEUE_URL: str | None = None
    SQS_AUDIT_QUEUE_URL: str | None = None

    DDB_AUDIT_TABLE: str = "BlogAuditLogs"

    JWT_SECRET: str = "please-change-me"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRES_IN: int = 3600  # seconds

    CORS_ORIGINS: List[str] = Field(default_factory=lambda: ["http://localhost:5173"])

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def split_origins(cls, value: str | List[str]) -> List[str]:
        """Allow providing comma separated origins via env var."""
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @model_validator(mode="after")
    def populate_derived_fields(self) -> "Settings":
        """Populate ARNs/URLs when not explicitly provided."""
        account = self.AWS_ACCOUNT_ID
        region = self.AWS_REGION

        if not self.SNS_IMAGE_TOPIC_ARN:
            self.SNS_IMAGE_TOPIC_ARN = f"arn:aws:sns:{region}:{account}:{self.SNS_IMAGE_TOPIC_NAME}"
        if not self.SNS_AUDIT_TOPIC_ARN:
            self.SNS_AUDIT_TOPIC_ARN = f"arn:aws:sns:{region}:{account}:{self.SNS_AUDIT_TOPIC_NAME}"

        endpoint_host = "localstack:4566" if "localstack" in (self.AWS_ENDPOINT_URL or "") else f"sqs.{region}.amazonaws.com"

        if not self.SQS_IMAGE_QUEUE_URL:
            self.SQS_IMAGE_QUEUE_URL = f"http://{endpoint_host}/{account}/{self.SQS_IMAGE_QUEUE_NAME}"
        if not self.SQS_AUDIT_QUEUE_URL:
            self.SQS_AUDIT_QUEUE_URL = f"http://{endpoint_host}/{account}/{self.SQS_AUDIT_QUEUE_NAME}"

        return self


@lru_cache
def get_settings() -> Settings:
    """Return a cached settings instance."""
    return Settings()
