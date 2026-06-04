# Development

## Quick start

From the repo root:

```bash
npm run setup
```

That installs:

- editable Python packages into `./.venv`
- the Next.js web dependencies in [`packages/web`](/Users/sonnyfullerton/Projects/Pred%20options/Meridian/packages/web)

## Run the stack

API only:

```bash
npm run dev:api
```

Web only:

```bash
npm run dev:web
```

Both together:

```bash
npm run dev
```

Local defaults:

- API: `http://127.0.0.1:8000`
- Web: `http://127.0.0.1:3000`

## Environment

Optional overrides can live in `.env`:

```bash
MERIDIAN_API_CORS_ORIGINS=http://127.0.0.1:3000,http://localhost:3000,http://127.0.0.1:3001,http://localhost:3001
MERIDIAN_API_KALSHI_BASE_URL=https://api.elections.kalshi.com/trade-api/v2
MERIDIAN_API_KALSHI_WS_URL=wss://api.elections.kalshi.com/trade-api/ws/v2
MERIDIAN_API_KALSHI_API_KEY_ID=replace-with-your-kalshi-api-key-id
MERIDIAN_API_KALSHI_PRIVATE_KEY_PATH=/absolute/path/to/.secrets/kalshi.key
MERIDIAN_API_MARKET_SOURCE_MODE=live
MERIDIAN_API_HISTORY_ROOT=/absolute/path/to/data/historical
MERIDIAN_API_DB_PATH=/absolute/path/to/data/cache/paper_trading.sqlite3
NEXT_PUBLIC_MERIDIAN_API_BASE_URL=http://127.0.0.1:8000
```

Kalshi credentials are now handled entirely by the API process. Put your downloaded private key at `.secrets/kalshi.key` and point `MERIDIAN_API_KALSHI_PRIVATE_KEY_PATH` at it. The browser never receives the key material.

`MERIDIAN_API_MARKET_SOURCE_MODE` supports:

- `live`: only use Kalshi
- `demo`: only use the local seeded demo market feed
- `auto`: try Kalshi first, then fall back to demo markets when discovery fails or returns empty
