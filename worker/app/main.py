"""Background worker that consumes SQS messages and processes images."""

from __future__ import annotations

import json
import logging
import time
import uuid
from io import BytesIO

import boto3
from botocore.exceptions import ClientError
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app import models
from app.config import get_settings

settings = get_settings()
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("worker")

engine = create_engine(settings.DATABASE_URL, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def boto3_client(service: str):
    return boto3.client(
        service,
        region_name=settings.AWS_REGION,
        endpoint_url=settings.AWS_ENDPOINT_URL,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
    )


def boto3_resource(service: str):
    return boto3.resource(
        service,
        region_name=settings.AWS_REGION,
        endpoint_url=settings.AWS_ENDPOINT_URL,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
    )


sqs_client = boto3_client("sqs")
s3_client = boto3_client("s3")
dynamodb = boto3_resource("dynamodb")
audit_table = dynamodb.Table(settings.DDB_AUDIT_TABLE)


def write_audit(action: str, details: dict):
    audit_table.put_item(
        Item={
            "id": str(uuid.uuid4()),
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "action": action,
            "actor": "image-processor",
            "details": details,
        }
    )


def process_image_message(message: dict) -> None:
    payload = json.loads(message["Body"])
    if "Message" in payload:
        payload = json.loads(payload["Message"])

    post_id = payload["post_id"]
    bucket = payload["bucket"]
    object_key = payload["object_key"]

    logger.info("Processing post %s", post_id)

    buffer = BytesIO()
    s3_client.download_fileobj(bucket, object_key, buffer)
    buffer.seek(0)

    image = Image.open(buffer)
    image.thumbnail((settings.IMAGE_MAX_WIDTH, settings.IMAGE_MAX_HEIGHT))

    output = BytesIO()
    image.convert("RGB").save(output, format="JPEG", quality=90)
    output.seek(0)

    filename = object_key.split("/")[-1]
    stem = filename.rsplit(".", 1)[0] if "." in filename else filename
    processed_key = f"processed/{stem}.jpg"
    s3_client.put_object(
        Bucket=settings.S3_PROCESSED_BUCKET,
        Key=processed_key,
        Body=output.getvalue(),
        ContentType="image/jpeg",
    )
    s3_client.delete_object(Bucket=bucket, Key=object_key)

    public_url = f"{settings.PUBLIC_ASSET_BASE_URL}/{processed_key}"

    with SessionLocal() as session:
        post: models.Post | None = session.query(models.Post).filter(models.Post.id == post_id).first()
        if not post:
            logger.warning("Post %s not found; skipping DB update", post_id)
        else:
            post.status = "ACTIVE"
            post.processed_object_key = processed_key
            post.public_url = public_url
            session.commit()

    write_audit("PROCESS_IMAGE", {"post_id": post_id, "processed_key": processed_key})
    logger.info("Finished processing post %s", post_id)


def run():
    logger.info("Starting worker loop")
    while True:
        try:
            response = sqs_client.receive_message(
                QueueUrl=settings.SQS_IMAGE_QUEUE_URL,
                MaxNumberOfMessages=5,
                WaitTimeSeconds=10,
            )
        except ClientError as exc:
            logger.error("Unable to poll queue: %s", exc)
            time.sleep(5)
            continue

        messages = response.get("Messages", [])
        if not messages:
            continue

        for message in messages:
            receipt_handle = message["ReceiptHandle"]
            try:
                process_image_message(message)
                sqs_client.delete_message(QueueUrl=settings.SQS_IMAGE_QUEUE_URL, ReceiptHandle=receipt_handle)
            except Exception as exc:
                logger.exception("Failed to process message: %s", exc)
                write_audit("PROCESS_IMAGE_FAILED", {"error": str(exc)})
                time.sleep(1)


if __name__ == "__main__":
    run()
