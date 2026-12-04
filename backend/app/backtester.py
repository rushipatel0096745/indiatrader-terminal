from __future__ import annotations

import math
from typing import Any

import numpy as np

from .algo_engine import STRATEGIES
from .instruments import get_instrument
from .models import BacktestResult, Candle, EquityPoint, Tick
from .paper_oms import PaperOMS


def _make_tick(symbol: str, tick_size: float, price: float, ts: int, vol: int) -> Tick:
    spread_ticks = 1 if price < 2000 else 2
    half = tick_size * spread_ticks
    bid = round(round((price - half) / tick_size) * tick_size, 2)
    ask = round(round((price + half) / tick_size) * tick_size, 2)
    return Tick(
        symbol=symbol,
        timestamp=ts,
        ltp=round(round(price / tick_size) * tick_size, 2),
        bid=bid,
        ask=ask,
        volume=vol,
    )


def run_backtest(
    algo_id: str,
    symbol: str,
    timeframe: str,
    candles: list[Candle],
    params: dict[str, Any],
    initial_capital: float = 1_000_000.0,
    slippage_bps: float = 2.0,
) -> BacktestResult:
    cls = STRATEGIES.get(algo_id)
    if not cls:
        raise ValueError(f"Unknown algo: {algo_id}")

    inst = get_instrument(symbol)
    if len(candles) < 30:
        raise ValueError("Need at least 30 candles to run backtest")

    oms = PaperOMS(initial_capital=initial_capital, slippage_bps=slippage_bps)
    logs: list[str] = []

    def _log(msg: str) -> None:
        logs.append(msg)

    strategy = cls(oms, inst.symbol, params, _log)

    # Seed first 25 bars for indicator warmup, then simulate bar-by-bar on the rest
    warmup = min(25, len(candles) // 3)
    strategy.seed_history(candles[:warmup])

    peak_equity = initial_capital
    max_dd = 0.0
    max_dd_pct = 0.0
    equity_curve: list[EquityPoint] = []
    bar_equities: list[float] = [initial_capital]

    for bar in candles[warmup:]:
        # Realistic intra-bar tick path:
        # Bullish bar: open -> low -> high -> close
        # Bearish bar: open -> high -> low -> close
        path = (
            (bar.open, bar.low, bar.high, bar.close)
            if bar.close >= bar.open
            else (bar.open, bar.high, bar.low, bar.close)
        )
        for px in path:
            t = _make_tick(inst.symbol, inst.tick_size, px, bar.time, max(1, bar.volume // 4))
            oms.on_tick(t)
            strategy.on_tick(t)

        strategy.on_bar(bar)

        acc = oms.get_account_summary()
        eq = acc.equity
        peak_equity = max(peak_equity, eq)
        dd = peak_equity - eq
        dd_pct = (dd / peak_equity) * 100.0 if peak_equity > 0 else 0.0
        max_dd = max(max_dd, dd)
        max_dd_pct = max(max_dd_pct, dd_pct)

        equity_curve.append(
            EquityPoint(
                time=bar.time,
                equity=round(eq, 2),
                drawdown_pct=round(dd_pct, 2),
            )
        )
        bar_equities.append(eq)

    # Close any remaining open position at the final bar close for clean reporting
    if oms.get_positions():
        for pos in list(oms.get_positions()):
            oms.close_position(pos.symbol, pos.product, tag="BACKTEST:EOD")
        acc = oms.get_account_summary()
        if equity_curve:
            equity_curve[-1].equity = round(acc.equity, 2)

    acc = oms.get_account_summary()
    trades = oms.get_trades()

    # Round-trip closed trade stats (trades with non-zero realized_pnl or closing trades)
    closing_pnls = [t.realized_pnl for t in trades if t.realized_pnl != 0.0]
    wins = [p for p in closing_pnls if p > 0]
    losses = [p for p in closing_pnls if p < 0]
    total_closed = len(closing_pnls)
    win_rate = (len(wins) / total_closed * 100.0) if total_closed > 0 else 0.0

    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else (99.99 if gross_profit > 0 else 0.0)

    # Sharpe ratio (annualized approx from bar returns)
    eq_arr = np.array(bar_equities, dtype=float)
    returns = np.diff(eq_arr) / np.where(eq_arr[:-1] > 0, eq_arr[:-1], 1.0)
    if len(returns) > 1 and np.std(returns) > 1e-12:
        # Approx bars per year (252 trading days * ~375 1m bars/day for 1m, scaled)
        bars_per_day = {"1m": 375, "5m": 75, "15m": 25, "1h": 6.25, "1d": 1}.get(timeframe, 75)
        sharpe = float((np.mean(returns) / np.std(returns)) * math.sqrt(252 * bars_per_day))
    else:
        sharpe = 0.0

    net_pnl = round(acc.equity - initial_capital, 2)
    return_pct = round((net_pnl / initial_capital) * 100.0, 2) if initial_capital > 0 else 0.0

    return BacktestResult(
        algo_id=algo_id,
        symbol=inst.symbol,
        timeframe=timeframe,
        params=strategy.params,
        candles_tested=len(candles) - warmup,
        initial_capital=round(initial_capital, 2),
        final_equity=round(acc.equity, 2),
        net_pnl=net_pnl,
        gross_pnl=round(acc.realized_pnl, 2),
        total_charges=round(acc.total_charges, 2),
        return_pct=return_pct,
        total_trades=len(trades),
        winning_trades=len(wins),
        losing_trades=len(losses),
        win_rate_pct=round(win_rate, 2),
        profit_factor=round(min(99.99, profit_factor), 2),
        max_drawdown=round(max_dd, 2),
        max_drawdown_pct=round(max_dd_pct, 2),
        sharpe_ratio=round(sharpe, 2),
        equity_curve=equity_curve,
        trades=trades,
        logs=logs[-50:],
    )
