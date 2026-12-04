from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

import numpy as np

from .instruments import get_instrument
from .models import (
    AlgoInfo,
    AlgoStatus,
    Candle,
    OrderType,
    PlaceOrderRequest,
    ProductType,
    Side,
    Tick,
)
from .paper_oms import PaperOMS


def _ema(values: list[float], period: int) -> Optional[float]:
    if len(values) < period:
        return None
    arr = np.array(values, dtype=float)
    alpha = 2.0 / (period + 1.0)
    ema_val = arr[0]
    for v in arr[1:]:
        ema_val = alpha * v + (1.0 - alpha) * ema_val
    return float(ema_val)


def _rsi(values: list[float], period: int = 14) -> Optional[float]:
    if len(values) < period + 1:
        return None
    deltas = np.diff(np.array(values[-(period + 1) :], dtype=float))
    gains = np.where(deltas > 0, deltas, 0.0)
    losses = np.where(deltas < 0, -deltas, 0.0)
    avg_gain = float(np.mean(gains))
    avg_loss = float(np.mean(losses))
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return float(100.0 - (100.0 / (1.0 + rs)))


class BaseStrategy:
    id: str = "base"
    name: str = "Base Strategy"
    description: str = ""
    default_params: dict[str, Any] = {}

    def __init__(self, oms: PaperOMS, symbol: str, params: dict[str, Any], log_fn) -> None:
        self.oms = oms
        self.symbol = symbol.upper()
        self.params = {**self.default_params, **params}
        self.log = log_fn
        self.closes: list[float] = []
        self.highs: list[float] = []
        self.lows: list[float] = []
        self.last_bar_time: int = 0

    def seed_history(self, candles: list[Candle]) -> None:
        self.closes = [c.close for c in candles[-200:]]
        self.highs = [c.high for c in candles[-200:]]
        self.lows = [c.low for c in candles[-200:]]
        if candles:
            self.last_bar_time = candles[-1].time

    def current_qty(self, product: ProductType = ProductType.MIS) -> int:
        for pos in self.oms.get_positions():
            if pos.symbol == self.symbol and pos.product == product:
                return pos.quantity
        return 0

    def buy(self, lots: int = 1, product: ProductType = ProductType.MIS) -> None:
        inst = get_instrument(self.symbol)
        qty = lots * inst.lot_size
        order = self.oms.place_order(
            PlaceOrderRequest(
                symbol=self.symbol,
                side=Side.BUY,
                order_type=OrderType.MARKET,
                product=product,
                quantity=qty,
                tag=f"ALGO:{self.id}",
            )
        )
        self.log(f"BUY {qty} {self.symbol} -> {order.status.value} ({order.status_message})")

    def sell(self, lots: int = 1, product: ProductType = ProductType.MIS) -> None:
        inst = get_instrument(self.symbol)
        qty = lots * inst.lot_size
        order = self.oms.place_order(
            PlaceOrderRequest(
                symbol=self.symbol,
                side=Side.SELL,
                order_type=OrderType.MARKET,
                product=product,
                quantity=qty,
                tag=f"ALGO:{self.id}",
            )
        )
        self.log(f"SELL {qty} {self.symbol} -> {order.status.value} ({order.status_message})")

    def close_all(self, product: ProductType = ProductType.MIS) -> None:
        order = self.oms.close_position(self.symbol, product, tag=f"ALGO:{self.id}")
        if order:
            self.log(f"CLOSE {self.symbol} -> {order.status.value} ({order.status_message})")

    def on_bar(self, bar: Candle) -> None:
        pass

    def on_tick(self, tick: Tick) -> None:
        pass


class EmaRsiStrategy(BaseStrategy):
    id = "ema_rsi"
    name = "EMA Crossover + RSI Filter"
    description = (
        "Buys when Fast EMA crosses above Slow EMA with RSI < overbought; "
        "sells when Fast EMA crosses below Slow EMA with RSI > oversold. Includes % Stop-Loss & Target."
    )
    default_params = {
        "fast_ema": 9,
        "slow_ema": 21,
        "rsi_period": 14,
        "lots": 1,
        "sl_pct": 0.4,
        "tp_pct": 0.8,
    }

    def __init__(self, oms: PaperOMS, symbol: str, params: dict[str, Any], log_fn) -> None:
        super().__init__(oms, symbol, params, log_fn)
        self.prev_diff: Optional[float] = None
        self.entry_price: Optional[float] = None

    def on_tick(self, tick: Tick) -> None:
        qty = self.current_qty()
        if qty == 0 or self.entry_price is None:
            return
        sl_pct = float(self.params.get("sl_pct", 0.4)) / 100.0
        tp_pct = float(self.params.get("tp_pct", 0.8)) / 100.0

        if qty > 0:
            if tick.ltp <= self.entry_price * (1.0 - sl_pct):
                self.log(f"Stop-Loss hit @ ₹{tick.ltp:,.2f}")
                self.close_all()
                self.entry_price = None
            elif tick.ltp >= self.entry_price * (1.0 + tp_pct):
                self.log(f"Target hit @ ₹{tick.ltp:,.2f}")
                self.close_all()
                self.entry_price = None
        elif qty < 0:
            if tick.ltp >= self.entry_price * (1.0 + sl_pct):
                self.log(f"Stop-Loss hit @ ₹{tick.ltp:,.2f}")
                self.close_all()
                self.entry_price = None
            elif tick.ltp <= self.entry_price * (1.0 - tp_pct):
                self.log(f"Target hit @ ₹{tick.ltp:,.2f}")
                self.close_all()
                self.entry_price = None

    def on_bar(self, bar: Candle) -> None:
        if bar.time == self.last_bar_time and self.closes:
            self.closes[-1] = bar.close
            self.highs[-1] = bar.high
            self.lows[-1] = bar.low
            return

        self.last_bar_time = bar.time
        self.closes.append(bar.close)
        self.highs.append(bar.high)
        self.lows.append(bar.low)
        if len(self.closes) > 250:
            self.closes.pop(0)
            self.highs.pop(0)
            self.lows.pop(0)

        fast_p = int(self.params.get("fast_ema", 9))
        slow_p = int(self.params.get("slow_ema", 21))
        rsi_p = int(self.params.get("rsi_period", 14))
        lots = int(self.params.get("lots", 1))

        fast = _ema(self.closes, fast_p)
        slow = _ema(self.closes, slow_p)
        rsi = _rsi(self.closes, rsi_p)
        if fast is None or slow is None or rsi is None:
            return

        diff = fast - slow
        qty = self.current_qty()

        if self.prev_diff is not None:
            # Bullish crossover
            if self.prev_diff <= 0 < diff and rsi < 70:
                if qty < 0:
                    self.close_all()
                if self.current_qty() == 0:
                    self.log(f"Bullish EMA({fast_p}/{slow_p}) cross, RSI={rsi:.1f}")
                    self.buy(lots=lots)
                    self.entry_price = bar.close
            # Bearish crossover
            elif self.prev_diff >= 0 > diff and rsi > 30:
                if qty > 0:
                    self.close_all()
                if self.current_qty() == 0:
                    self.log(f"Bearish EMA({fast_p}/{slow_p}) cross, RSI={rsi:.1f}")
                    self.sell(lots=lots)
                    self.entry_price = bar.close

        self.prev_diff = diff


class OrbBreakoutStrategy(BaseStrategy):
    id = "orb_breakout"
    name = "Range Breakout + Trailing Stop"
    description = (
        "Tracks high/low of the last N bars and enters on breakout with a trailing stop-loss."
    )
    default_params = {
        "lookback": 12,
        "lots": 1,
        "trail_pct": 0.35,
    }

    def __init__(self, oms: PaperOMS, symbol: str, params: dict[str, Any], log_fn) -> None:
        super().__init__(oms, symbol, params, log_fn)
        self.best_price: Optional[float] = None

    def on_tick(self, tick: Tick) -> None:
        qty = self.current_qty()
        if qty == 0 or self.best_price is None:
            return
        trail = float(self.params.get("trail_pct", 0.35)) / 100.0
        if qty > 0:
            self.best_price = max(self.best_price, tick.ltp)
            if tick.ltp <= self.best_price * (1.0 - trail):
                self.log(f"Trailing SL hit (LONG) @ ₹{tick.ltp:,.2f}")
                self.close_all()
                self.best_price = None
        else:
            self.best_price = min(self.best_price, tick.ltp)
            if tick.ltp >= self.best_price * (1.0 + trail):
                self.log(f"Trailing SL hit (SHORT) @ ₹{tick.ltp:,.2f}")
                self.close_all()
                self.best_price = None

    def on_bar(self, bar: Candle) -> None:
        if bar.time == self.last_bar_time and self.closes:
            self.closes[-1] = bar.close
            self.highs[-1] = bar.high
            self.lows[-1] = bar.low
            return

        lookback = int(self.params.get("lookback", 12))
        lots = int(self.params.get("lots", 1))

        if len(self.highs) >= lookback and self.current_qty() == 0:
            range_high = max(self.highs[-lookback:])
            range_low = min(self.lows[-lookback:])
            if bar.close > range_high:
                self.log(f"Upside breakout > ₹{range_high:,.2f}")
                self.buy(lots=lots)
                self.best_price = bar.close
            elif bar.close < range_low:
                self.log(f"Downside breakdown < ₹{range_low:,.2f}")
                self.sell(lots=lots)
                self.best_price = bar.close

        self.last_bar_time = bar.time
        self.closes.append(bar.close)
        self.highs.append(bar.high)
        self.lows.append(bar.low)
        if len(self.closes) > 250:
            self.closes.pop(0)
            self.highs.pop(0)
            self.lows.pop(0)


STRATEGIES: dict[str, type[BaseStrategy]] = {
    EmaRsiStrategy.id: EmaRsiStrategy,
    OrbBreakoutStrategy.id: OrbBreakoutStrategy,
}


class AlgoRunner:
    def __init__(self, oms: PaperOMS) -> None:
        self.oms = oms
        self.active: Optional[BaseStrategy] = None
        self.timeframe: str = "1m"
        self.logs: list[str] = []

    def list_algos(self) -> list[AlgoInfo]:
        return [
            AlgoInfo(
                id=cls.id,
                name=cls.name,
                description=cls.description,
                params=cls.default_params,
            )
            for cls in STRATEGIES.values()
        ]

    def _append_log(self, msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.logs.append(f"[{ts}] {msg}")
        if len(self.logs) > 100:
            self.logs.pop(0)

    def start(self, algo_id: str, symbol: str, timeframe: str, params: dict[str, Any], history: list[Candle]) -> AlgoStatus:
        cls = STRATEGIES.get(algo_id)
        if not cls:
            raise ValueError(f"Unknown algo: {algo_id}")
        self.timeframe = timeframe
        self.active = cls(self.oms, symbol, params, self._append_log)
        self.active.seed_history(history)
        self._append_log(f"Started {cls.name} on {symbol.upper()} ({timeframe})")
        return self.status()

    def stop(self) -> AlgoStatus:
        if self.active:
            self._append_log(f"Stopped {self.active.name} on {self.active.symbol}")
            self.active = None
        return self.status()

    def on_tick(self, tick: Tick) -> None:
        if self.active and tick.symbol == self.active.symbol:
            self.active.on_tick(tick)

    def on_bar(self, symbol: str, timeframe: str, bar: Candle) -> None:
        if self.active and symbol == self.active.symbol and timeframe == self.timeframe:
            self.active.on_bar(bar)

    def status(self) -> AlgoStatus:
        if not self.active:
            return AlgoStatus(running=False, logs=list(self.logs))
        return AlgoStatus(
            running=True,
            algo_id=self.active.id,
            symbol=self.active.symbol,
            timeframe=self.timeframe,
            params=self.active.params,
            logs=list(self.logs),
        )
