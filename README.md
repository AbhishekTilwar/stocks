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
MCP_API_KEY=dev-secret .venv/bin/uvicorn app.main:app \
  --host 0.0.0.0 --port 10000
```

The local application requires Firestore credentials. Tests use the in-memory
repository and do not contact Firestore.

## Environment variables

| Variable | Required | Purpose |
| --- | --- | --- |
| `MCP_API_KEY` | Yes | Secret used by `X-API-Key` or `Authorization: Bearer` |
| `FIREBASE_PROJECT_ID` | Yes | Google Cloud project |
| `FIREBASE_CREDENTIALS_JSON` | One credential method | Full service-account JSON as a Render secret |
| `GOOGLE_APPLICATION_CREDENTIALS` | One credential method | Local path to service-account JSON |
| `MCP_ALLOWED_HOSTS` | Yes | Comma-separated exact Host values, including Render host |
| `RATE_LIMIT_PER_MINUTE` | No | MCP requests per minute per client |
| `LOG_LEVEL` | No | Python logging level |
| `PORT` | Render sets | HTTP port |

Use either `FIREBASE_CREDENTIALS_JSON` or
`GOOGLE_APPLICATION_CREDENTIALS`, not both. Never commit credentials.

## Browser Firebase configuration

The public browser configuration is in
[web/firebase-config.js](web/firebase-config.js). It initializes both Firestore
and Cloud Storage for browser clients. Firebase web API keys are identifiers,
not service-account credentials. Protect the project with Firebase Authentication
and Firestore/Storage security rules; do not put a service-account key in this
file.

## Firestore setup

1. Create a Google Cloud project and Firestore database in Native mode.
2. Create a service account with `Cloud Datastore User` (or the least-privilege
   role required by your organization).
3. Download the JSON key for local development.
4. For Render, paste the complete JSON as `FIREBASE_CREDENTIALS_JSON`.
5. Deploy indexes:

```bash
firebase deploy --only firestore:indexes --project <project-id>
```

The repository definition is in `firestore.indexes.json`.

## Render deployment

1. Create a Render Blueprint from `render.yaml`.
2. Set `MCP_API_KEY`, `FIREBASE_PROJECT_ID`,
   `FIREBASE_CREDENTIALS_JSON`, and `MCP_ALLOWED_HOSTS`.
3. Set `MCP_ALLOWED_HOSTS` to the exact Render hostname, for example
   `stock-analysis-mcp.onrender.com`.
4. Deploy and verify `/health`.
5. The MCP endpoint is `https://<render-host>/mcp`.

No deployment is claimed by this repository. After deploying, run:

```bash
MCP_API_KEY=<mcp-api-key> .venv/bin/python \
  scripts/verify_deployment.py https://<render-host>
```

The script prints status only and never prints the API key.

## ChatGPT MCP connection

Use the deployed base URL plus `/mcp`. If the connector supports custom headers:

```json
{
  "url": "https://<render-host>/mcp",
  "headers": {
    "X-API-Key": "<mcp-api-key>"
  }
}
```

`Authorization: Bearer <mcp-api-key>` is also accepted. The server uses
Streamable HTTP and requires `Accept: application/json, text/event-stream`.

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

The repository includes `scripts/keepalive.py` and a scheduled GitHub Actions
workflow. The workflow runs every five minutes and pings the public `/health`
endpoint every five seconds for approximately 4.75 minutes. GitHub scheduled
workflows have an unavoidable minimum five-minute cadence, so a separate
external uptime monitor is preferable if exact uninterrupted five-second
intervals are required.

Create a GitHub Actions secret named `KEEPALIVE_URL` with:

```text
https://<render-host>/health
```

The workflow is in `.github/workflows/keepalive.yml`. It does not require an
MCP API key because `/health` is intentionally public.

## Evaluation semantics

- Actual prices must be supplied by ChatGPT/Kite.
- Target/stop hits require supplied OHLC bars.
- Missing bars produce `NEUTRAL` outcome and explicit insufficiency reasons.
- MFE/MAE are calculated from supplied bars.
- Hypothetical return includes brokerage, taxes, and slippage percentages.
- Actual realised return remains `null` because the server does not execute
  trades or receive fills.
- SIDEWAYS accuracy uses a transparent 1% tolerance.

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
