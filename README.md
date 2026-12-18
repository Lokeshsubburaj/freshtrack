# FreshTrack

A serverless markdown assistant for supermarket fresh produce.

**The problem:** At the 2pm markdown round, staff walk every shelf looking for labelled stock that expires today or tomorrow. Items get missed and go to waste without ever being discounted. The existing expiry checklist (dairy, meat and grocery only) has no unit counts and still lists items that have already sold out.

**The idea:** expected units left = units ordered − units sold. FreshTrack builds the 2pm worklist from that number, so staff go straight to the items that need a markdown.

```
Client ──► API Gateway ──► Lambda (batches / sales / markdowns) ──► DynamoDB (single table + GSI1)
                                   X-Ray tracing on everything
```

| Endpoint | What it does |
|---|---|
| `POST /batches` | Record a delivery: `{sku, name, orderedQty, expiryDate, department?}` |
| `GET /batches?expiry=YYYY-MM-DD` or `?sku=X` | List batches with `expectedLeft` |
| `GET/DELETE /batches/{batchId}` | Get or delete one batch |
| `POST /sales` | `{sku, qty}`. Takes units from the oldest batch first (FIFO), all-or-nothing |
| `GET /markdowns?date=YYYY-MM-DD` | The worklist. Double markdowns (expiring today, max 78%) come first, then first markdowns (expiring tomorrow). Sold-out items are hidden |

---

## Day 1 setup (one-time, about 30 min)

### 1. Lock down the account (do this first)
1. Sign in as root, then go to **Billing → Budgets → Create budget**. Choose a monthly cost budget of **$5** with an email alert at 80%.
2. Turn on **MFA on root**, then stop using root.
3. **IAM Identity Center** (or IAM) → create a user `lokesh-dev` with `AdministratorAccess` and MFA. Use this user from now on.
4. Set the region to **ap-southeast-2 (Sydney)**.

### 2. Install tools
```bash
# AWS CLI v2 + SAM CLI (see the AWS docs for your OS), then:
aws configure sso          # or: aws configure  (access keys for lokesh-dev)
aws sts get-caller-identity  # should show lokesh-dev, NOT root
sam --version
```

### 3. Run the tests locally (no AWS needed)
```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pytest -q          # 13 passed
cfn-lint template.yaml
```

### 4. Deploy
```bash
sam build
sam deploy --guided      # stack name: freshtrack-dev, region: ap-southeast-2,
                         # "BatchesFunction has no authentication. OK?" → y (Cognito comes in Week 2)
```
Copy the `ApiUrl` output.

### 5. Try it out
```bash
API=https://xxxx.execute-api.ap-southeast-2.amazonaws.com/dev
TMR=$(date -d tomorrow +%F)        # macOS: date -v+1d +%F

curl -s -X POST $API/batches -d "{\"sku\":\"SPN120\",\"name\":\"Baby Spinach 120g\",\"orderedQty\":12,\"expiryDate\":\"$TMR\"}"
curl -s -X POST $API/sales   -d '{"sku":"SPN120","qty":10}'
curl -s $API/markdowns       # → Baby Spinach, expectedLeft: 2, stage: FIRST
```

### 6. Commit
```bash
git init && git add . && git commit -m "Day 1: FreshTrack SAM skeleton - batches, sales, markdown list"
```

### Tear down when idle
```bash
sam delete --stack-name freshtrack-dev
```

---

## DVA concepts already in this code (know why each is there)

| Where | Concept |
|---|---|
| `common.table()` | Create clients **outside the handler** so warm starts reuse them |
| `SK = BATCH#<expiry>#...` | Sort-key design: one **Query** with `between` gets a date range, so no **Scan** is needed |
| `GSI1` | **GSI** for a second access pattern (by SKU), oldest expiry first |
| `put_item(... attribute_not_exists)` | **Conditional write** that never overwrites |
| `transact_write_items` + `soldQty <= :limit` | **Transactions** and **optimistic concurrency**: two tills can't oversell |
| `ttl` attribute | **TTL** is in epoch **seconds**. Old batches are deleted for free |
| `DynamoDBReadPolicy` on markdowns | **Least privilege** with SAM policy templates |
| `Tracing: Active` | **X-Ray** active tracing |
| `MethodSettings` throttling | **API Gateway** stage throttling (429s) |
| `arm64` | Graviton is cheaper per ms |

## Known shortcuts (Week 2+ backlog)
- **No auth yet.** Week 2 adds a Cognito user pool and authorizer.
- `GET /batches/{id}` filters inside the store partition. Add a batchId GSI, or put the id in the URL path with expiry and sku.
- Queries don't paginate past 1 MB (`LastEvaluatedKey`). That's fine for one store.
- Single store hard-coded through `STORE_ID`. Make it multi-store with the Cognito group or a claim.
- Week 3: CSV upload of the day's deliveries → S3 → SQS (+DLQ) → Lambda. EventBridge at 1:30pm → SNS "markdown list ready".
