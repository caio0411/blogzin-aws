"""Utility helpers to register audit logs in DynamoDB."""

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from app.aws import get_dynamodb_resource
from app.config import get_settings

settings = get_settings()


def write_audit_log(action: str, actor: str, details: dict[str, Any]) -> None:
    """Persist a log entry to DynamoDB."""
    table = get_dynamodb_resource().Table(settings.DDB_AUDIT_TABLE)
    table.put_item(
        Item={
            "id": str(uuid4()),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "action": action,
            "actor": actor,
            "details": details,
        }
    )

