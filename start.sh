#!/usr/bin/env bash
set -e

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "Starting IndiaTrader Backend (FastAPI on :8000)..."
(cd "$ROOT_DIR/backend" && .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload) &
BACKEND_PID=$!

echo "Starting IndiaTrader Frontend (Vite on :5173)..."
(cd "$ROOT_DIR/frontend" && npm run dev) &
FRONTEND_PID=$!

trap "kill $BACKEND_PID $FRONTEND_PID 2>/dev/null || true" EXIT

echo ""
echo "IndiaTrader Terminal is running:"
echo "  UI:  http://localhost:5173"
echo "  API: http://127.0.0.1:8000/docs"
echo ""
wait
