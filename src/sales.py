"""/sales  - record units sold for a SKU; they come off the oldest batches first."""
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

import common
from logic import allocate_sale

MAX_RETRIES = 3


def handler(event, context):
    try:
        body = common.parse_body(event)
        sku, qty = body.get("sku"), int(body.get("qty", 0))
        if not sku:
            raise ValueError("sku is required")
        updated = record_sale(sku, qty)
        return common.respond(200, {"sku": sku, "qty": qty, "allocated": updated})
    except ValueError as e:
        return common.respond(400, {"error": str(e)})


def record_sale(sku, qty):
    t = common.table()
    for _attempt in range(MAX_RETRIES):
        batches = t.query(
            IndexName="GSI1",
            KeyConditionExpression=Key("GSI1PK").eq(common.sku_gsi_pk(sku)),
        )["Items"]
        if not batches:
            raise ValueError(f"no batches on record for sku {sku}")
        plan = allocate_sale(batches, qty, common.today())
        try:
            # All-or-nothing across batches. Each update is guarded so two
            # tills selling at once can't push soldQty past orderedQty.
            t.meta.client.transact_write_items(TransactItems=[
                {"Update": {
                    "TableName": t.name,
                    "Key": {"PK": b["PK"], "SK": b["SK"]},
                    "UpdateExpression": "SET soldQty = soldQty + :n",
                    "ConditionExpression": "soldQty <= :limit",
                    "ExpressionAttributeValues": {":n": n, ":limit": int(b["orderedQty"]) - n},
                }} for b, n in plan
            ])
            return [{"batchId": b["batchId"], "expiryDate": b["expiryDate"], "units": n}
                    for b, n in plan]
        except ClientError as e:
            if e.response["Error"]["Code"] != "TransactionCanceledException":
                raise
            # Someone else sold the same stock first: re-read and try again
    raise ValueError("stock changed while recording sale; please retry")
