from datetime import date

import pytest

from logic import allocate_sale, build_markdown_list, markdown_stage, remaining, validate_batch

TODAY = date(2026, 8, 12)


def b(bid, expiry, ordered, sold=0, sku="SPN120"):
    return {"batchId": bid, "sku": sku, "name": "Baby Spinach 120g",
            "expiryDate": expiry, "orderedQty": ordered, "soldQty": sold}


def test_spinach_example():
    # 12 ordered, 10 sold, expires tomorrow -> 2 left, first markdown
    rows = build_markdown_list([b("a", "2026-08-13", 12, 10)], TODAY)
    assert rows[0]["expectedLeft"] == 2
    assert rows[0]["stage"] == "FIRST"


def test_sold_out_items_are_hidden():
    assert build_markdown_list([b("a", "2026-08-12", 12, 12)], TODAY) == []


def test_double_markdown_listed_first():
    rows = build_markdown_list([b("t", "2026-08-13", 20, 0), b("d", "2026-08-12", 5, 3)], TODAY)
    assert [r["stage"] for r in rows] == ["DOUBLE", "FIRST"]
    assert rows[0]["maxDiscountPct"] == 78


def test_stages():
    assert markdown_stage(date(2026, 8, 12), TODAY) == "DOUBLE"
    assert markdown_stage(date(2026, 8, 13), TODAY) == "FIRST"
    assert markdown_stage(date(2026, 8, 11), TODAY) == "EXPIRED"
    assert markdown_stage(date(2026, 8, 20), TODAY) is None


def test_sale_fifo_across_batches():
    plan = allocate_sale([b("new", "2026-08-15", 10), b("old", "2026-08-13", 3)], 5, TODAY)
    assert [(x["batchId"], n) for x, n in plan] == [("old", 3), ("new", 2)]


def test_sale_skips_expired_batches():
    plan = allocate_sale([b("exp", "2026-08-10", 10), b("ok", "2026-08-14", 10)], 4, TODAY)
    assert plan[0][0]["batchId"] == "ok"


def test_sale_more_than_stock():
    with pytest.raises(ValueError):
        allocate_sale([b("a", "2026-08-13", 2)], 5, TODAY)


def test_remaining_never_negative():
    assert remaining(b("a", "2026-08-13", 2, 5)) == 0


@pytest.mark.parametrize("body", [
    {"sku": "X", "name": "Y", "orderedQty": 0, "expiryDate": "2026-08-13"},
    {"sku": "X", "name": "Y", "orderedQty": 5, "expiryDate": "13/08/2026"},
    {"sku": "X", "orderedQty": 5, "expiryDate": "2026-08-13"},
])
def test_bad_batches_rejected(body):
    with pytest.raises(ValueError):
        validate_batch(body)
