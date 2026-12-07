# IndiaTrader — Agent Context & Project Guide

MetaTrader-style Indian paper trading and algorithmic trading web terminal for NSE/BSE equities, indices, and futures, with an exchange-agnostic core.

## Tech Stack
- **Backend (`backend/`)**: Python 3, FastAPI (`0.115.6`), Uvicorn, Pydantic v2, WebSockets, `yfinance`, `pandas`, `numpy`. Virtualenv at `backend/.venv`.
- **Frontend (`frontend/`)**: React 18, TypeScript, Vite (`--port 5173`), `lightweight-charts`, `lucide-react`.

## Running Locally
- Start both services: `./start.sh` (Backend on `http://127.0.0.1:8000`, Swagger at `/docs`; Frontend on `http://localhost:5173`).
- Backend only: `cd backend && .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload`
- Frontend only: `cd frontend && npm run dev`
- Frontend typecheck & build: `cd frontend && npm run build` (`tsc -b && vite build`)

## Key Architecture
- `backend/app/main.py`: FastAPI app, REST endpoints, and WebSocket streaming.
- `backend/app/models.py`: Shared Pydantic models & enums (`AssetClass`, `ProductType`, `Side`, `Instrument`, `ChargesBreakdown`, etc.).
- `backend/app/instruments.py`: Supported NSE/BSE instruments, lot sizes (`NIFTY_FUT` 75, `BANKNIFTY_FUT` 30, `SENSEX_FUT` 20), and exchange-agnostic metadata.
- `backend/app/market_engine.py`: Seeds historical candles via `yfinance` (with synthetic fallback when offline), streams Bid/Ask ticks, and drives Market Replay (`1x`–`20x`).
- `backend/app/paper_oms.py`: Paper order management system—spread + slippage (`2 bps` default), lot-size enforcement, and margin checks (`MIS`, `CNC`, `NRML`).
- `backend/app/charges.py`: Indian discount-broker transaction charges (`calculate_indian_charges`: brokerage, STT, exchange txn, SEBI fee, stamp duty, 18% GST).
- `backend/app/algo_engine.py`: Built-in Python algo strategies (`ema_rsi`, `orb_breakout`), live logs, and chart trade markers.
- `backend/app/backtester.py`: Historical strategy backtesting engine.
- `frontend/src/App.tsx`: Main terminal UI; `frontend/src/types.ts` mirrors backend API shapes.
- `frontend/src/components/ChartPanel.tsx` & `EquityCurveChart.tsx`: `lightweight-charts` candlestick/marker and equity curve views.

## Conventions & Guidelines
- Keep the core market/OMS models exchange-agnostic where possible so foreign indices/instruments can be added cleanly.
- Keep `frontend/src/types.ts` in sync with `backend/app/models.py` whenever API payloads change.
- Financial/charge values in `charges.py` are rounded to 2 decimal places (`round(..., 2)`).
- After frontend changes, run `npm run build` in `frontend/` to verify TypeScript compilation (`tsc -b`) and Vite bundling.
