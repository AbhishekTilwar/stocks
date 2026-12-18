# Stock Analysis MCP Server

Production-oriented Python MCP server for immutable stock prediction tracking,
midday reassessment, market snapshots, evaluation, and reporting. It does not
generate recommendations or place trades.

## Architecture

- Official MCP Python SDK with Streamable HTTP at `/mcp`
- FastAPI-independent Starlette HTTP app with public `/health`
- Firestore Admin SDK repository
- Pydantic request validation
- In-memory repository for tests
- API-key middleware, request IDs, logging, and per-client rate limiting

The server accepts market data and predictions from ChatGPT/Kite. It never
invents prices or confidence scores.

## Collections

| Collection | Purpose |
| --- | --- |
| `stocks` | Dynamic stock registry |
| `stock_keys` | Exchange/symbol duplicate guard |
| `predictions` | Immutable original predictions and amendments |
| `reassessments` | Midday reassessments linked to predictions |
| `market_snapshots` | Supplied Kite/ChatGPT market data |
| `evaluations` | Reproducible prediction outcomes |
| `evaluation_history` | Immutable audit records for evaluation corrections |
| `daily_reports` | Generated daily summaries |
| `system_config` | Future global configuration |
| `idempotency_keys` | Retry-safe write records |

Predictions are never updated after creation. Amendments create a new prediction
with `amends_prediction_id` and an incremented version.

## Local setup

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
.venv/bin/python -m pytest -q
.venv/bin/uvicorn app.main:app \
  --host 0.0.0.0 --port 10000
```

The local application requires Firestore credentials. Tests use the in-memory
repository and do not contact Firestore.

## Environment variables

| Variable | Required | Purpose |
| --- | --- | --- |
| `FIREBASE_PROJECT_ID` | Yes | Google Cloud project |
| `FIREBASE_SERVICE_ACCOUNT_BASE64` | Render | Base64-encoded service-account JSON |
| `FIREBASE_SERVICE_ACCOUNT_FILE` | Local | Path to a service-account JSON file |
| `KEEPALIVE_URL` | No | Optional full `/health` URL override |
| `KEEPALIVE_INTERVAL_SECONDS` | No | In-process ping interval; default 5 |
| `CORS_ALLOWED_ORIGINS` | No | Comma-separated Vercel dashboard origins |
| `RATE_LIMIT_PER_MINUTE` | No | MCP requests per minute per client |
| `LOG_LEVEL` | No | Python logging level |
| `PORT` | Render sets | HTTP port |

For Render, set `FIREBASE_SERVICE_ACCOUNT_BASE64` to the Base64 encoding of the
complete service-account JSON. The application decodes it and passes the JSON
object directly to `credentials.Certificate()`. It never uses Application
Default Credentials.

Generate the Render value locally without printing the credential:

```bash
base64 -i firebase-service-account.json | tr -d '\n'
```

Copy the resulting single-line value into the Render environment variable.
Do not commit the JSON file or paste the Base64 value into source code.

For local development, set `FIREBASE_SERVICE_ACCOUNT_FILE` to a JSON file path.
Never commit the file or paste its contents into logs.

## Browser Firebase configuration

The public browser configuration is in
[web/firebase-config.js](web/firebase-config.js). It initializes Firestore
for browser clients. Firebase web API keys are identifiers, not service-account
credentials. Protect the project with Firebase Authentication and Firestore
security rules; do not put a service-account key in this file.

## Firestore setup

1. Create a Google Cloud project and Firestore database in Native mode.
2. Create a service account with `Cloud Datastore User` (or the least-privilege
   role required by your organization).
3. Download the JSON key for local development.
4. For Render, Base64-encode the complete JSON and set
   `FIREBASE_SERVICE_ACCOUNT_BASE64`.
5. Deploy indexes:

```bash
firebase deploy --only firestore:indexes --project <project-id>
```

The repository definition is in `firestore.indexes.json`.

The Firebase CLI configuration is in `firebase.json`. When deploying with a
service account, set `GOOGLE_APPLICATION_CREDENTIALS` to the JSON file path
and run the command above.

## Render deployment

1. Create a Render Blueprint from `render.yaml`.
2. Set `FIREBASE_PROJECT_ID` and `FIREBASE_SERVICE_ACCOUNT_BASE64`.
3. Deploy and verify `/health`.
4. The MCP endpoint is `https://<render-host>/mcp`.

No deployment is claimed by this repository. After deploying, run:

```bash
.venv/bin/python scripts/verify_deployment.py https://<render-host>
```

The script prints status only.

## ChatGPT MCP connection

The server is public and does not require authentication, OAuth, PKCE, API
keys, or custom headers.

Use the MCP endpoint:

```json
{
  "url": "https://stocks-ukii.onrender.com/mcp"
}
```

The server uses Streamable HTTP and requires
`Accept: application/json, text/event-stream`.

## React dashboard

The React dashboard is in `dashboard/`. It reads verified evaluation records
from the backend REST API and never connects directly to Firebase.

Local setup:

```bash
cd dashboard
cp .env.example .env
npm install
npm run dev
```

Set `VITE_API_BASE_URL` to the backend origin, for example:

```text
VITE_API_BASE_URL=https://stocks-ukii.onrender.com
```

The dashboard production build:

```bash
cd dashboard
npm test
npm run build
```

For Vercel:

1. Import the repository and set the root directory to `dashboard`.
2. Set `VITE_API_BASE_URL` to the Render backend origin.
3. Set `CORS_ALLOWED_ORIGINS` on Render to the Vercel dashboard origin.
4. Deploy with the included `vercel.json` SPA rewrite.

The dashboard displays backend outcomes only. It does not calculate or decide
prediction success.

## Example tool calls

MCP tools use a nested `request` argument because the SDK validates each request
with Pydantic.

```json
{
  "name": "add_stock",
  "arguments": {
    "request": {
      "trading_symbol": "SWIGGY",
      "company_name": "Swiggy Limited",
      "exchange": "NSE",
      "sector": "Consumer Services",
      "enabled": true,
      "tags": ["sample"],
      "idempotency_key": "add-swiggy-v1"
    }
  }
}
```

```json
{
  "name": "save_prediction",
  "arguments": {
    "request": {
      "stock_id": "<uuid>",
      "analysis_date": "2026-01-05",
      "analysis_timestamp": "2026-01-05T03:30:00Z",
      "analysis_session": "morning",
      "reference_price": 100,
      "decision": "WAIT",
      "expected_direction": "UP",
      "confidence_score": 72,
      "reasoning": "ChatGPT-supplied analysis",
      "prediction_horizon": "1 day",
      "idempotency_key": "swiggy-morning-v1"
    }
  }
}
```

Example response for `add_stock`:

```json
{
  "success": true,
  "stock": {
    "stock_id": "<uuid>",
    "trading_symbol": "SWIGGY",
    "exchange": "NSE",
    "enabled": true,
    "active": true
  }
}
```

`WAIT` remains a directional forecast. `SELL` is evaluated as a directional
forecast and theoretical short return; no trade is opened.

## Swiggy NSE end-to-end workflow

1. Call `add_stock` once with `SWIGGY`, `NSE`, and a unique idempotency key.
2. Call `list_stocks` with `enabled_only: true` to retrieve the active registry.
3. ChatGPT/Kite fetches the morning OHLC/LTP and ChatGPT creates analysis.
4. Call `save_prediction` with the stock UUID and a unique idempotency key.
5. At midday, call `save_market_snapshot` and then
   `save_midday_reassessment`.
6. At closing, call `save_market_snapshot`, then `evaluate_prediction` with
   actual price, OHLC bars, and calendar status.
7. Call `get_daily_report` for the analysis date and
   `get_stock_performance` for the stock UUID.

The server never fetches Kite data or creates the analysis. ChatGPT supplies
all market prices and reasoning.

## Keepalive

The backend runs an in-process keepalive task when it starts. On Render it uses
the automatically supplied `RENDER_EXTERNAL_URL` and pings
`<RENDER_EXTERNAL_URL>/health` every five seconds. You can override the target
with `KEEPALIVE_URL` or change the interval with
`KEEPALIVE_INTERVAL_SECONDS`.

The keepalive target is public and does not require an MCP API key. The task
starts and stops with the application lifespan.

## Evaluation semantics

- Actual prices must be supplied by ChatGPT/Kite.
- Target/stop hits require supplied OHLC bars.
- Missing bars produce `NEUTRAL` outcome and explicit insufficiency reasons.
- MFE/MAE are calculated from supplied bars.
- Hypothetical return includes brokerage, taxes, and slippage percentages.
- Actual realised return remains `null` because the server does not execute
  trades or receive fills.
- SIDEWAYS accuracy uses a transparent 1% tolerance.

### Entry-first chronological evaluation

The evaluator sorts supplied candles by timestamp and checks entry activation
before target or stop-loss levels. A prediction remains `PENDING_ENTRY` until
its configured entry condition is reached. `WAIT` predictions do not assume a
position; when no explicit condition is stored, the evaluator infers a
`AT_OR_ABOVE` or `AT_OR_BELOW` condition only from target/stop placement.

For candle-boundary ordering, a level is considered touched when it falls
within the candle's high/low range. Entry activation is checked against the
configured entry price. Target and stop-loss are evaluated only in candles
with timestamps at or after entry activation. If both levels fall within the
same post-entry candle, the result is `AMBIGUOUS` and
`requires_intrabar_data` is set; finer-grained data can be supplied for a
controlled correction.

Missing candles and non-trading-day context produce `INVALID_DATA`. A
prediction becomes `NO_ENTRY_EXPIRED` only
when its configured horizon ends without entry activation. Existing evaluation
records are backward-compatible: records without `evaluation_status` are
read using their legacy `outcome`.

The `evaluate_prediction` tool returns `action` as `created`, `updated`, or
`unchanged`. Repeated identical evaluations are idempotent. A confirmed
terminal result is protected unless `allow_correction` is true; corrections
are written to `evaluation_history`.

## Tests

```bash
.venv/bin/python -m pytest -q
```

Tests cover duplicate stocks, soft delete/re-enable, immutable predictions,
amendments, idempotency, reassessment linking, evaluation calculations,
missing market bars, and API-key authentication.

## Sample seed

The sample seed is intentionally isolated in `scripts/seed_swiggy.py`. The
application has no hardcoded stock values.
