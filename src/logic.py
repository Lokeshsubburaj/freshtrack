"""Pure business logic. No AWS calls here, so it's easy to unit test.

Mirrors the real Coles fresh produce process:
  - expires TOMORROW -> first markdown (fixed %, set by the system)
  - expires TODAY    -> double markdown (staff pick %, max 78%)
"""
from datetime import date, timedelta

MAX_DOUBLE_MARKDOWN_PCT = 78


def remaining(batch: dict) -> int:
    """Expected units still on shelf = ordered - sold (never below 0)."""
    return max(int(batch["orderedQty"]) - int(batch.get("soldQty", 0)), 0)


def markdown_stage(expiry: date, today: date) -> str | None:
    """Which markdown round (if any) a batch belongs to on `today`."""
    if expiry == today:
        return "DOUBLE"
    if expiry == today + timedelta(days=1):
        return "FIRST"
    if expiry < today:
        return "EXPIRED"
    return None


def build_markdown_list(batches: list[dict], today: date) -> list[dict]:
    """Turn raw batches into the staff worklist.

    Drops anything already sold out (the problem with the existing
    dairy/meat list) and sorts DOUBLE first, then by most units left.
    """
    rows = []
    for b in batches:
        left = remaining(b)
        stage = markdown_stage(date.fromisoformat(b["expiryDate"]), today)
        if left == 0 or stage not in ("FIRST", "DOUBLE"):
            continue
        rows.append({
            "batchId": b["batchId"],
            "sku": b["sku"],
            "name": b["name"],
            "department": b.get("department", "produce"),
            "expiryDate": b["expiryDate"],
            "expectedLeft": left,
            "stage": stage,
            "maxDiscountPct": MAX_DOUBLE_MARKDOWN_PCT if stage == "DOUBLE" else None,
        })
    order = {"DOUBLE": 0, "FIRST": 1}
    rows.sort(key=lambda r: (order[r["stage"]], -r["expectedLeft"]))
    return rows


def allocate_sale(batches: list[dict], qty: int, today: date) -> list[tuple[dict, int]]:
    """Split a sale across batches, oldest expiry first (FIFO, like stock rotation).

    Returns [(batch, units_taken), ...]. Skips expired and sold-out batches.
    Raises ValueError if there isn't enough stock on record.
    """
    if qty <= 0:
        raise ValueError("qty must be positive")
    plan, left_to_place = [], qty
    for b in sorted(batches, key=lambda b: b["expiryDate"]):
        if date.fromisoformat(b["expiryDate"]) < today:
            continue
        take = min(remaining(b), left_to_place)
        if take > 0:
            plan.append((b, take))
            left_to_place -= take
        if left_to_place == 0:
            return plan
    raise ValueError(f"not enough stock on record: short by {left_to_place}")


def validate_batch(body: dict) -> dict:
    """Check a new-delivery payload. Returns a cleaned dict or raises ValueError."""
    missing = [k for k in ("sku", "name", "orderedQty", "expiryDate") if k not in body]
    if missing:
        raise ValueError(f"missing fields: {', '.join(missing)}")
    try:
        qty = int(body["orderedQty"])
        date.fromisoformat(body["expiryDate"])
    except (TypeError, ValueError):
        raise ValueError("orderedQty must be a whole number, expiryDate must be YYYY-MM-DD")
    if qty <= 0:
        raise ValueError("orderedQty must be positive")
    return {
        "sku": str(body["sku"]).strip(),
        "name": str(body["name"]).strip(),
        "department": str(body.get("department", "produce")).strip(),
        "orderedQty": qty,
        "expiryDate": body["expiryDate"],
    }
