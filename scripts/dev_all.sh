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

cleanup() {
  if [[ -n "${API_PID:-}" ]]; then
    kill "$API_PID" >/dev/null 2>&1 || true
  fi
  if [[ -n "${WEB_PID:-}" ]]; then
    kill "$WEB_PID" >/dev/null 2>&1 || true
  fi
}

trap cleanup EXIT INT TERM

./scripts/dev_api.sh &
API_PID=$!

NEXT_PUBLIC_MERIDIAN_API_BASE_URL="${NEXT_PUBLIC_MERIDIAN_API_BASE_URL:-http://127.0.0.1:8000}" \
  npm --prefix packages/web run dev -- --hostname 127.0.0.1 --port 3000 &
WEB_PID=$!

wait "$API_PID" "$WEB_PID"
