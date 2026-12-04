# IndiaTrader — MetaTrader-Style Indian Paper Trading & Algo Terminal

A free, zero-demat-required paper trading and algorithmic trading web terminal built for **Indian equities and indices** (`NIFTY50`, `BANKNIFTY`, `SENSEX`, Index Futures, and major NSE stocks), designed with an exchange-agnostic core so foreign indices can be plugged in later.

## Features
- **100% Free Market Data & Replay**: Seeds real NSE/BSE historical candles via `yfinance` (with automatic synthetic fallback if offline), streams realistic Bid/Ask ticks, and includes a **Market Replay** mode (`1x`–`20x` speed) to test algos anytime.
- **Realistic Indian Paper OMS**:
  - Bid/Ask spread + configurable slippage (`2 bps` default)
  - NSE/BSE lot-size enforcement (`NIFTY_FUT` 75, `BANKNIFTY_FUT` 30, `SENSEX_FUT` 20)
  - Margin checks (`MIS` intraday, `CNC` delivery, `NRML` F&O)
  - Indian transaction charges (Brokerage, STT, Exchange Txn Charge, SEBI Fee, Stamp Duty, 18% GST)
- **Built-in Python Algo Engine**:
  - **EMA Crossover + RSI Filter** (`ema_rsi`) with Stop-Loss & Target
  - **Range Breakout + Trailing Stop** (`orb_breakout`)
  - Live algo logs & Buy/Sell markers plotted directly on the chart.

## Quick Start

```bash
chmod +x start.sh
./start.sh
```

Then open **http://localhost:5173** in your browser.
