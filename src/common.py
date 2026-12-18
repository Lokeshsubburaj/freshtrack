"""Shared helpers: table handle, keys, store-local date, JSON responses."""
import json
import os
from datetime import datetime, date
from decimal import Decimal
from zoneinfo import ZoneInfo

import boto3

# Created once per container, reused across warm invocations (DVA exam favourite)
_table = None


def table():
    global _table
    if _table is None:
        _table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
    return _table


def store_id() -> str:
    return os.environ.get("STORE_ID", "brisbane-001")


def today() -> date:
    """'Today' in the store's timezone, not UTC (Lambda runs in UTC)."""
    return datetime.now(ZoneInfo(os.environ.get("TZ_NAME", "Australia/Brisbane"))).date()


# ---- key design ----
# Batch item:  PK = STORE#<store>   SK = BATCH#<expiry>#<sku>#<batchId>
#              GSI1PK = SKU#<store>#<sku>   GSI1SK = <expiry>#<batchId>
# Putting expiry first in SK means "everything expiring on date X" is one Query.
def batch_pk() -> str:
    return f"STORE#{store_id()}"


def batch_sk(expiry: str, sku: str, batch_id: str) -> str:
    return f"BATCH#{expiry}#{sku}#{batch_id}"


def sku_gsi_pk(sku: str) -> str:
    return f"SKU#{store_id()}#{sku}"


def _default(o):
    if isinstance(o, Decimal):
        return int(o) if o == o.to_integral_value() else float(o)
    raise TypeError


def respond(status: int, body) -> dict:
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body, default=_default),
    }


def parse_body(event) -> dict:
    try:
        return json.loads(event.get("body") or "{}")
    except json.JSONDecodeError:
        raise ValueError("body must be valid JSON")


def clean(item: dict) -> dict:
    """Strip internal key attributes before returning to the client."""
    return {k: v for k, v in item.items() if k not in ("PK", "SK", "GSI1PK", "GSI1SK", "ttl")}
