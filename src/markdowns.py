"""/markdowns  - the 2pm worklist: what's expiring today/tomorrow and how many
units *should* still be on the shelf. Go straight to those items instead of
checking every shelf."""
from datetime import date, timedelta

from boto3.dynamodb.conditions import Key

import common
from logic import build_markdown_list


def handler(event, context):
    qs = event.get("queryStringParameters") or {}
    try:
        day = date.fromisoformat(qs["date"]) if qs.get("date") else common.today()
    except ValueError:
        return common.respond(400, {"error": "date must be YYYY-MM-DD"})

    t = common.table()
    # Expiry sits at the front of the sort key, so a date RANGE is one Query
    lo = f"BATCH#{day.isoformat()}"
    hi = f"BATCH#{(day + timedelta(days=1)).isoformat()}#\uffff"
    items = t.query(
        KeyConditionExpression=Key("PK").eq(common.batch_pk()) & Key("SK").between(lo, hi)
    )["Items"]

    rows = build_markdown_list(items, day)
    return common.respond(200, {
        "date": day.isoformat(),
        "doubleMarkdown": sum(r["stage"] == "DOUBLE" for r in rows),
        "firstMarkdown": sum(r["stage"] == "FIRST" for r in rows),
        "items": rows,
    })
