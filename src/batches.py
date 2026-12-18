"""/batches  - a batch = one delivery of one SKU with one expiry date."""
import uuid
from datetime import date, datetime, timedelta, timezone

from boto3.dynamodb.conditions import Key

import common
from logic import remaining, validate_batch


def handler(event, context):
    method = event["httpMethod"]
    batch_id = (event.get("pathParameters") or {}).get("batchId")
    try:
        if method == "POST":
            return create(common.parse_body(event))
        if method == "GET" and batch_id:
            return get(batch_id)
        if method == "GET":
            return list_batches(event.get("queryStringParameters") or {})
        if method == "DELETE":
            return delete(batch_id)
        return common.respond(405, {"error": "method not allowed"})
    except ValueError as e:
        return common.respond(400, {"error": str(e)})


def create(body):
    b = validate_batch(body)
    batch_id = uuid.uuid4().hex[:12]
    expiry = date.fromisoformat(b["expiryDate"])
    item = {
        "PK": common.batch_pk(),
        "SK": common.batch_sk(b["expiryDate"], b["sku"], batch_id),
        "GSI1PK": common.sku_gsi_pk(b["sku"]),
        "GSI1SK": f"{b['expiryDate']}#{batch_id}",
        "batchId": batch_id,
        **b,
        "soldQty": 0,
        "createdAt": datetime.now(timezone.utc).isoformat(),
        # TTL must be epoch SECONDS; keep 30 days after expiry for waste history
        "ttl": int(datetime.combine(expiry + timedelta(days=30), datetime.min.time(),
                                    tzinfo=timezone.utc).timestamp()),
    }
    # Conditional put: never silently overwrite an existing item
    common.table().put_item(Item=item, ConditionExpression="attribute_not_exists(PK)")
    return common.respond(201, common.clean(item))


def list_batches(qs):
    """GET /batches?expiry=YYYY-MM-DD  or  ?sku=XYZ  (no filter = whole store)."""
    t = common.table()
    if qs.get("sku"):
        resp = t.query(IndexName="GSI1",
                       KeyConditionExpression=Key("GSI1PK").eq(common.sku_gsi_pk(qs["sku"])))
    else:
        prefix = f"BATCH#{qs['expiry']}" if qs.get("expiry") else "BATCH#"
        resp = t.query(KeyConditionExpression=Key("PK").eq(common.batch_pk())
                       & Key("SK").begins_with(prefix))
    items = [{**common.clean(i), "expectedLeft": remaining(i)} for i in resp["Items"]]
    return common.respond(200, {"count": len(items), "items": items})


def _find(batch_id):
    # Week 1 shortcut: filter on the store partition. Fine for one store's
    # few hundred live batches. Week 2 idea: add a GSI keyed on batchId.
    resp = common.table().query(
        KeyConditionExpression=Key("PK").eq(common.batch_pk()) & Key("SK").begins_with("BATCH#"),
        FilterExpression="batchId = :b",
        ExpressionAttributeValues={":b": batch_id},
    )
    return resp["Items"][0] if resp["Items"] else None


def get(batch_id):
    item = _find(batch_id)
    if not item:
        return common.respond(404, {"error": "batch not found"})
    return common.respond(200, {**common.clean(item), "expectedLeft": remaining(item)})


def delete(batch_id):
    item = _find(batch_id)
    if not item:
        return common.respond(404, {"error": "batch not found"})
    common.table().delete_item(Key={"PK": item["PK"], "SK": item["SK"]})
    return common.respond(204, {})
