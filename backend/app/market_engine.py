from __future__ import annotations

import asyncio
import math
import random
import time
from typing import Awaitable, Callable, Optional

import numpy as np
import yfinance as yf

from .instruments import INSTRUMENTS, get_instrument
from .models import Candle, Instrument, Tick

TIMEFRAME_SECONDS = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "1h": 3600,
    "1d": 86400,
}

YF_INTERVAL_MAP = {
    "1m": ("5d", "1m"),
    "5m": ("1mo", "5m"),
    "15m": ("1mo", "15m"),
    "1h": ("3mo", "1h"),
    "1d": ("1y", "1d"),
}


def _round_tick(price: float, tick_size: float) -> float:
    return round(round(price / tick_size) * tick_size, 2)


def _generate_synthetic_candles(inst: Instrument, timeframe: str, count: int = 240) -> list[Candle]:
    """Deterministic-feeling geometric random walk fallback if Yahoo Finance is unreachable."""
    tf_sec = TIMEFRAME_SECONDS.get(timeframe, 60)
    now = int(time.time())
    end_bar = now - (now % tf_sec)
    start_bar = end_bar - count * tf_sec

    rng = random.Random(hash(inst.symbol + timeframe) & 0xFFFFFFFF)
    price = inst.base_price
    vol_scale = 0.0014 * math.sqrt(tf_sec / 60.0)
    candles: list[Candle] = []

    for i in range(count):
        t = start_bar + i * tf_sec
        o = _round_tick(price, inst.tick_size)
        drift = rng.gauss(0.0, vol_scale)
        c = _round_tick(max(inst.tick_size * 10, o * (1.0 + drift)), inst.tick_size)
        wick_up = abs(rng.gauss(0.0, vol_scale * 0.6)) * o
        wick_dn = abs(rng.gauss(0.0, vol_scale * 0.6)) * o
        h = _round_tick(max(o, c) + wick_up, inst.tick_size)
        l = _round_tick(max(inst.tick_size, min(o, c) - wick_dn), inst.tick_size)
        v = rng.randint(1500, 45000)
        candles.append(Candle(time=t, open=o, high=h, low=l, close=c, volume=v))
        price = c
    return candles


def fetch_candles_sync(symbol: str, timeframe: str = "1m") -> list[Candle]:
    inst = get_instrument(symbol)
    period, interval = YF_INTERVAL_MAP.get(timeframe, ("5d", "1m"))
    if not inst.yf_ticker:
        return _generate_synthetic_candles(inst, timeframe)

    try:
        ticker = yf.Ticker(inst.yf_ticker)
        df = ticker.history(period=period, interval=interval, auto_adjust=False)
        if df is None or df.empty:
            return _generate_synthetic_candles(inst, timeframe)

        # Futures basis offset if symbol is a FUT contract mapped to spot yf_ticker
        basis = 1.0025 if inst.underlying else 1.0
        candles: list[Candle] = []
        for idx, row in df.iterrows():
            ts = int(idx.timestamp())
            o = _round_tick(float(row["Open"]) * basis, inst.tick_size)
            h = _round_tick(float(row["High"]) * basis, inst.tick_size)
            l = _round_tick(float(row["Low"]) * basis, inst.tick_size)
            c = _round_tick(float(row["Close"]) * basis, inst.tick_size)
            v = int(row["Volume"]) if not np.isnan(row["Volume"]) and row["Volume"] > 0 else random.randint(1200, 15000)
            if h < max(o, c):
                h = max(o, c)
            if l > min(o, c):
                l = min(o, c)
            candles.append(Candle(time=ts, open=o, high=h, low=l, close=c, volume=v))
        return candles[-300:] if len(candles) > 300 else candles
    except Exception:
        return _generate_synthetic_candles(inst, timeframe)


class MarketEngine:
    """
    Streams realistic Bid/Ask ticks and live updating candles across all instruments.
    Supports:
    - Continuous Live Simulation (seeded from latest real NSE/BSE prices)
    - Market Replay (replaying historical bars tick-by-tick at 1x-20x speed)
    - Pluggable future BrokerFeedAdapter (DhanHQ / Fyers / AngelOne / Upstox)
    """

    def __init__(self) -> None:
        self.candles_cache: dict[tuple[str, str], list[Candle]] = {}
        self.replay_queues: dict[str, list[Candle]] = {}
        self.latest_ticks: dict[str, Tick] = {}
        self.prev_close: dict[str, float] = {}

        self.mode: str = "LIVE_SIM"  # "LIVE_SIM" | "REPLAY"
        self.playing: bool = True
        self.speed: int = 1
        self.active_symbol: str = "NIFTY50"
        self.active_timeframe: str = "1m"

        self._tick_listeners: list[Callable[[Tick], Awaitable[None]]] = []
        self._bar_listeners: list[Callable[[str, str, Candle], Awaitable[None]]] = []
        self._task: Optional[asyncio.Task] = None

    def add_tick_listener(self, cb: Callable[[Tick], Awaitable[None]]) -> None:
        self._tick_listeners.append(cb)

    def add_bar_listener(self, cb: Callable[[str, str, Candle], Awaitable[None]]) -> None:
        self._bar_listeners.append(cb)

    async def initialize(self) -> None:
        # Preload 1m candles for all instruments in parallel threads
        loop = asyncio.get_running_loop()
        symbols = list(INSTRUMENTS.keys())
        results = await asyncio.gather(
            *[loop.run_in_executor(None, fetch_candles_sync, sym, "1m") for sym in symbols]
        )
        for sym, candles in zip(symbols, results):
            self.candles_cache[(sym, "1m")] = candles
            if candles:
                last = candles[-1]
                first = candles[0]
                self.prev_close[sym] = first.open
                self.latest_ticks[sym] = self._make_tick(get_instrument(sym), last.close, last.time, last.volume)

    async def get_candles(self, symbol: str, timeframe: str = "1m") -> list[Candle]:
        key = (symbol.upper(), timeframe)
        if key not in self.candles_cache:
            loop = asyncio.get_running_loop()
            candles = await loop.run_in_executor(None, fetch_candles_sync, symbol.upper(), timeframe)
            self.candles_cache[key] = candles
        return self.candles_cache[key]

    def start_replay(self, symbol: str, timeframe: str = "1m") -> list[Candle]:
        """Splits cached candles: first 80 as history, remaining as replay queue."""
        sym = symbol.upper()
        key = (sym, timeframe)
        all_candles = self.candles_cache.get(key) or fetch_candles_sync(sym, timeframe)
        if len(all_candles) > 100:
            split_idx = len(all_candles) - 80
            history = list(all_candles[:split_idx])
            future = list(all_candles[split_idx:])
        else:
            split_idx = max(10, len(all_candles) // 2)
            history = list(all_candles[:split_idx])
            future = list(all_candles[split_idx:])

        self.candles_cache[key] = history
        self.replay_queues[sym] = future
        self.mode = "REPLAY"
        self.active_symbol = sym
        self.active_timeframe = timeframe
        self.playing = True
        if history:
            last = history[-1]
            self.latest_ticks[sym] = self._make_tick(get_instrument(sym), last.close, last.time, last.volume)
        return history

    def set_live_sim(self) -> None:
        self.mode = "LIVE_SIM"
        self.playing = True

    def _make_tick(self, inst: Instrument, ltp: float, ts: int, vol: int = 0) -> Tick:
        # Realistic spread: ~1-3 ticks for liquid Indian indices/stocks
        spread_ticks = 1 if ltp < 2000 else 2
        half_spread = inst.tick_size * spread_ticks
        bid = _round_tick(ltp - half_spread, inst.tick_size)
        ask = _round_tick(ltp + half_spread, inst.tick_size)
        prev = self.prev_close.get(inst.symbol, ltp)
        change = round(ltp - prev, 2)
        change_pct = round((change / prev) * 100.0, 2) if prev else 0.0
        return Tick(
            symbol=inst.symbol,
            timestamp=ts,
            ltp=_round_tick(ltp, inst.tick_size),
            bid=bid,
            ask=ask,
            volume=vol,
            change=change,
            change_pct=change_pct,
        )

    async def run_loop(self) -> None:
        while True:
            interval = max(0.08, 0.8 / max(1, self.speed))
            await asyncio.sleep(interval)
            if not self.playing:
                continue

            if self.mode == "REPLAY":
                await self._step_replay()
            else:
                await self._step_live_sim()

    async def _step_replay(self) -> None:
        sym = self.active_symbol
        tf = self.active_timeframe
        queue = self.replay_queues.get(sym)
        if not queue:
            self.playing = False
            return

        next_bar = queue.pop(0)
        key = (sym, tf)
        candles = self.candles_cache.setdefault(key, [])
        candles.append(next_bar)
        if len(candles) > 400:
            candles.pop(0)

        inst = get_instrument(sym)
        # Emit 3 intra-bar ticks (open -> mid/high-low -> close) so stops/limits & algos feel realistic
        for px in (next_bar.open, next_bar.high if random.random() > 0.5 else next_bar.low, next_bar.close):
            tick = self._make_tick(inst, px, next_bar.time, next_bar.volume // 3)
            self.latest_ticks[sym] = tick
            for cb in self._tick_listeners:
                await cb(tick)

        for cb in self._bar_listeners:
            await cb(sym, tf, next_bar)

    async def _step_live_sim(self) -> None:
        # Update all instruments slightly, and emit bar updates for active symbol/timeframe
        for sym, inst in INSTRUMENTS.items():
            prev_tick = self.latest_ticks.get(sym)
            if not prev_tick:
                continue
            # Micro-tick move
            step_pct = random.gauss(0.0, 0.00035)
            new_ltp = _round_tick(max(inst.tick_size * 5, prev_tick.ltp * (1.0 + step_pct)), inst.tick_size)
            now_ts = int(time.time())
            tick = self._make_tick(inst, new_ltp, now_ts, prev_tick.volume + random.randint(5, 80))
            self.latest_ticks[sym] = tick
            for cb in self._tick_listeners:
                await cb(tick)

            # Update active timeframe candle
            for tf in ("1m", self.active_timeframe):
                key = (sym, tf)
                candles = self.candles_cache.get(key)
                if not candles:
                    continue
                tf_sec = TIMEFRAME_SECONDS.get(tf, 60)
                bar_ts = now_ts - (now_ts % tf_sec)
                last = candles[-1]
                is_new_bar = bar_ts > last.time
                if is_new_bar:
                    # Emit closed previous bar to algo listeners
                    if sym == self.active_symbol and tf == self.active_timeframe:
                        for cb in self._bar_listeners:
                            await cb(sym, tf, last)
                    new_bar = Candle(
                        time=bar_ts,
                        open=new_ltp,
                        high=new_ltp,
                        low=new_ltp,
                        close=new_ltp,
                        volume=random.randint(10, 100),
                    )
                    candles.append(new_bar)
                    if len(candles) > 400:
                        candles.pop(0)
                else:
                    last.high = max(last.high, new_ltp)
                    last.low = min(last.low, new_ltp)
                    last.close = new_ltp
                    last.volume += random.randint(5, 60)
                    if sym == self.active_symbol and tf == self.active_timeframe:
                        for cb in self._bar_listeners:
                            await cb(sym, tf, last)
