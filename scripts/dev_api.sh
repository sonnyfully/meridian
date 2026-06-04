#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [[ -f ".env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source ".env"
  set +a
fi

export PYTHONPATH="$ROOT_DIR/packages/engine/src:$ROOT_DIR/packages/api/src${PYTHONPATH:+:$PYTHONPATH}"
DEFAULT_CORS_ORIGINS="http://127.0.0.1:3000,http://localhost:3000,http://127.0.0.1:3001,http://localhost:3001"
if [[ -n "${MERIDIAN_API_CORS_ORIGINS:-}" ]]; then
  export MERIDIAN_API_CORS_ORIGINS="${MERIDIAN_API_CORS_ORIGINS},${DEFAULT_CORS_ORIGINS}"
else
  export MERIDIAN_API_CORS_ORIGINS="$DEFAULT_CORS_ORIGINS"
fi
export MERIDIAN_API_KALSHI_BASE_URL="${MERIDIAN_API_KALSHI_BASE_URL:-https://api.elections.kalshi.com/trade-api/v2}"
export MERIDIAN_API_KALSHI_WS_URL="${MERIDIAN_API_KALSHI_WS_URL:-wss://api.elections.kalshi.com/trade-api/ws/v2}"
export MERIDIAN_API_HISTORY_ROOT="${MERIDIAN_API_HISTORY_ROOT:-$ROOT_DIR/data/historical}"
export MERIDIAN_API_DB_PATH="${MERIDIAN_API_DB_PATH:-$ROOT_DIR/data/cache/paper_trading.sqlite3}"

exec "$ROOT_DIR/.venv/bin/python" -m uvicorn pm_options_api.main:app \
  --reload \
  --host 127.0.0.1 \
  --port 8000
