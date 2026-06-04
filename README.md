# Meridian

Options pricing and paper-trading stack for prediction-market contracts. Meridian models binary event contracts (probabilities in `(0, 1)`) with a Python pricing engine, a FastAPI backend, and a Next.js terminal UI.

## What it does

- **Pricing engine** — Generates option chains with logit-normal, jump-diffusion, and terminal-mixture models; Greeks, vol surfaces, and catalyst-aware repricing.
- **API** — Contract discovery, chain generation, vol surfaces, paper trading, historical replay, and live WebSocket streams (Kalshi or a local demo feed).
- **Web app** — Market watchlist, terminal, paper portfolio, and settings.

Market data modes: `live` (Kalshi), `demo` (seeded local universe), or `auto` (Kalshi with demo fallback).

## Prerequisites

- Python 3.11+
- Node.js 18+ and npm

## Quick start

```bash
# From the repo root
python3 -m venv .venv
npm run setup
cp .env.example .env
# Edit .env for Kalshi credentials if using live mode (optional in demo/auto)
npm run dev
```

| Service | URL |
|---------|-----|
| API | http://127.0.0.1:8000 |
| Web | http://127.0.0.1:3000 |

Run services separately:

```bash
npm run dev:api   # FastAPI + uvicorn
npm run dev:web   # Next.js
```

## Configuration

Copy [`.env.example`](.env.example) to `.env`. Tunable model and risk parameters live under [`config/`](config/) (YAML).

| Variable | Purpose |
|----------|---------|
| `MERIDIAN_API_MARKET_SOURCE_MODE` | `live`, `demo`, or `auto` |
| `MERIDIAN_API_KALSHI_API_KEY_ID` | Kalshi API key (live mode) |
| `MERIDIAN_API_KALSHI_PRIVATE_KEY_PATH` | Path to Kalshi private key (e.g. `.secrets/kalshi.key`) |
| `MERIDIAN_API_HISTORY_ROOT` | Local historical snapshot directory |
| `MERIDIAN_API_DB_PATH` | SQLite path for paper trading |
| `NEXT_PUBLIC_MERIDIAN_API_BASE_URL` | API URL for the browser |

Kalshi credentials are loaded only by the API process; they are never sent to the browser. See [`docs/development.md`](docs/development.md) for full setup notes.

## Repository layout

```
meridian/
├── config/           # contracts, pricing, events, risk limits (YAML)
├── docs/             # development guide, functionality snapshot, roadmap
├── packages/
│   ├── engine/       # pm-options — pricing, vol, risk
│   ├── api/          # pm-options-api — FastAPI + WebSockets
│   └── web/          # @meridian/web — Next.js UI
├── scripts/          # dev_api.sh, dev_all.sh
└── package.json      # setup and dev orchestration
```

Local runtime data (`data/historical/`, `data/cache/`, `.secrets/`) is gitignored.

## Tests

```bash
npm run setup:api
.venv/bin/python -m pytest packages/engine packages/api
npm run test:web
```

## Documentation

- [Development guide](docs/development.md)
- [Current functionality](docs/current_functionality.md)
- [Roadmap](docs/roadmap.md)

## Status

Active local development. Not production trading infrastructure — use paper mode and demo feeds for exploration.
