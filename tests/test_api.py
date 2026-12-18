"""End-to-end handler tests against a fake DynamoDB (moto). No AWS account needed."""
import json
from datetime import timedelta

import boto3
import pytest
from moto import mock_aws

import common


@pytest.fixture
def aws(monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-southeast-2")
    monkeypatch.setenv("TABLE_NAME", "FreshTrackTest")
    with mock_aws():
        boto3.client("dynamodb").create_table(
            TableName="FreshTrackTest", BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[{"AttributeName": n, "AttributeType": "S"}
                                  for n in ("PK", "SK", "GSI1PK", "GSI1SK")],
            KeySchema=[{"AttributeName": "PK", "KeyType": "HASH"},
                       {"AttributeName": "SK", "KeyType": "RANGE"}],
            GlobalSecondaryIndexes=[{
                "IndexName": "GSI1", "Projection": {"ProjectionType": "ALL"},
                "KeySchema": [{"AttributeName": "GSI1PK", "KeyType": "HASH"},
                              {"AttributeName": "GSI1SK", "KeyType": "RANGE"}]}],
        )
        common._table = None
        yield
        common._table = None


def call(handler, method, body=None, qs=None, path=None):
    resp = handler({"httpMethod": method, "body": json.dumps(body) if body else None,
                    "queryStringParameters": qs, "pathParameters": path}, None)
    return resp["statusCode"], json.loads(resp["body"])


def test_full_day(aws):
    import batches, markdowns, sales
    today = common.today()
    tmr = (today + timedelta(days=1)).isoformat()

    s, spinach = call(batches.handler, "POST", {"sku": "SPN120", "name": "Baby Spinach 120g",
                                                "orderedQty": 12, "expiryDate": tmr})
    assert s == 201
    call(batches.handler, "POST", {"sku": "KAL200", "name": "Kale 200g",
                                   "orderedQty": 6, "expiryDate": today.isoformat()})

    s, sale = call(sales.handler, "POST", {"sku": "SPN120", "qty": 10})
    assert s == 200 and sale["allocated"][0]["units"] == 10

    s, md = call(markdowns.handler, "GET")
    assert s == 200
    assert md["doubleMarkdown"] == 1 and md["firstMarkdown"] == 1
    assert md["items"][0]["name"] == "Kale 200g"               # DOUBLE first
    assert md["items"][1]["expectedLeft"] == 2                 # 12 - 10

    # Overselling is refused, stock unchanged
    s, err = call(sales.handler, "POST", {"sku": "SPN120", "qty": 5})
    assert s == 400
    s, got = call(batches.handler, "GET", path={"batchId": spinach["batchId"]})
    assert got["soldQty"] == 10

    # Sell the rest -> drops off the list
    call(sales.handler, "POST", {"sku": "SPN120", "qty": 2})
    s, md = call(markdowns.handler, "GET")
    assert md["firstMarkdown"] == 0

    s, _ = call(batches.handler, "DELETE", path={"batchId": spinach["batchId"]})
    assert s == 204
    s, _ = call(batches.handler, "GET", path={"batchId": spinach["batchId"]})
    assert s == 404


def test_bad_input(aws):
    import batches, markdowns
    assert call(batches.handler, "POST", {"sku": "X"})[0] == 400
    assert call(markdowns.handler, "GET", qs={"date": "tomorrow"})[0] == 400
