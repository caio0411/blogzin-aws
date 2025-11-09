"""Helpers to create boto3 clients/resources configured for LocalStack/AWS."""

from functools import lru_cache

import boto3

from app.config import get_settings

settings = get_settings()


def _client(service_name: str):
    return boto3.client(
        service_name,
        region_name=settings.AWS_REGION,
        endpoint_url=settings.AWS_ENDPOINT_URL,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
    )


def _resource(service_name: str):
    return boto3.resource(
        service_name,
        region_name=settings.AWS_REGION,
        endpoint_url=settings.AWS_ENDPOINT_URL,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
    )


@lru_cache
def get_s3_client():
    return _client("s3")


@lru_cache
def get_sns_client():
    return _client("sns")


@lru_cache
def get_sqs_client():
    return _client("sqs")


@lru_cache
def get_dynamodb_resource():
    return _resource("dynamodb")

