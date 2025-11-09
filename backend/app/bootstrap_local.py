"""Utility script to provision LocalStack resources required for Part 1."""

from __future__ import annotations

import json

from botocore.exceptions import ClientError

from app.aws import get_dynamodb_resource, get_s3_client, get_sns_client, get_sqs_client
from app.config import get_settings

settings = get_settings()


def ensure_bucket(bucket_name: str) -> None:
    s3 = get_s3_client()
    try:
        s3.head_bucket(Bucket=bucket_name)
        return
    except ClientError:
        pass

    params = {"Bucket": bucket_name}
    if settings.AWS_REGION != "us-east-1":
        params["CreateBucketConfiguration"] = {"LocationConstraint": settings.AWS_REGION}
    s3.create_bucket(**params)

    # Allow public read for processed bucket so the frontend can fetch images locally.
    if bucket_name == settings.S3_PROCESSED_BUCKET:
        policy = {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Sid": "AllowPublicRead",
                    "Effect": "Allow",
                    "Principal": "*",
                    "Action": ["s3:GetObject"],
                    "Resource": f"arn:aws:s3:::{bucket_name}/*",
                }
            ],
        }
        s3.put_bucket_policy(Bucket=bucket_name, Policy=json.dumps(policy))


def ensure_dynamodb_table() -> None:
    dynamodb = get_dynamodb_resource()
    table_names = [table.name for table in dynamodb.tables.all()]
    if settings.DDB_AUDIT_TABLE in table_names:
        return
    table = dynamodb.create_table(
        TableName=settings.DDB_AUDIT_TABLE,
        AttributeDefinitions=[
            {"AttributeName": "id", "AttributeType": "S"},
            {"AttributeName": "timestamp", "AttributeType": "S"},
        ],
        KeySchema=[
            {"AttributeName": "id", "KeyType": "HASH"},
            {"AttributeName": "timestamp", "KeyType": "RANGE"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )
    table.wait_until_exists()


def ensure_topic(topic_name: str) -> str:
    sns = get_sns_client()
    response = sns.create_topic(Name=topic_name)
    return response["TopicArn"]


def ensure_queue(queue_name: str) -> tuple[str, str]:
    sqs = get_sqs_client()
    response = sqs.create_queue(QueueName=queue_name)
    queue_url = response["QueueUrl"]
    attributes = sqs.get_queue_attributes(QueueUrl=queue_url, AttributeNames=["QueueArn"])
    queue_arn = attributes["Attributes"]["QueueArn"]
    return queue_url, queue_arn


def ensure_subscription(topic_arn: str, queue_arn: str) -> None:
    sns = get_sns_client()
    existing = sns.list_subscriptions_by_topic(TopicArn=topic_arn).get("Subscriptions", [])
    if any(sub["Endpoint"] == queue_arn for sub in existing):
        return
    sns.subscribe(
        TopicArn=topic_arn,
        Protocol="sqs",
        Endpoint=queue_arn,
        Attributes={"RawMessageDelivery": "true"},
    )


def allow_sns_to_publish(queue_url: str, queue_arn: str, topic_arn: str) -> None:
    sqs = get_sqs_client()
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Sid": f"Allow{topic_arn.split(':')[-1]}",
                "Effect": "Allow",
                "Principal": {"Service": "sns.amazonaws.com"},
                "Action": "sqs:SendMessage",
                "Resource": queue_arn,
                "Condition": {"ArnEquals": {"aws:SourceArn": topic_arn}},
            }
        ],
    }
    sqs.set_queue_attributes(
        QueueUrl=queue_url,
        Attributes={
            "Policy": json.dumps(policy),
        },
    )


def main() -> None:
    print("Provisioning LocalStack resources...")
    ensure_bucket(settings.S3_UNPROCESSED_BUCKET)
    ensure_bucket(settings.S3_PROCESSED_BUCKET)
    ensure_dynamodb_table()

    image_topic = ensure_topic(settings.SNS_IMAGE_TOPIC_NAME)
    audit_topic = ensure_topic(settings.SNS_AUDIT_TOPIC_NAME)

    image_queue_url, image_queue_arn = ensure_queue(settings.SQS_IMAGE_QUEUE_NAME)
    audit_queue_url, audit_queue_arn = ensure_queue(settings.SQS_AUDIT_QUEUE_NAME)

    allow_sns_to_publish(image_queue_url, image_queue_arn, image_topic)
    allow_sns_to_publish(audit_queue_url, audit_queue_arn, audit_topic)

    ensure_subscription(image_topic, image_queue_arn)
    ensure_subscription(audit_topic, audit_queue_arn)

    print("LocalStack bootstrap complete.")
    print(f"Image queue URL: {image_queue_url}")
    print(f"Audit queue URL: {audit_queue_url}")


if __name__ == "__main__":
    main()
