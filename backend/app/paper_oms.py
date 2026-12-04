from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Callable, Optional

from .charges import calculate_indian_charges
from .instruments import get_instrument
from .models import (
    AccountSummary,
    AssetClass,
    Instrument,
    Order,
    OrderStatus,
    OrderType,
    PlaceOrderRequest,
    Position,
    ProductType,
    Side,
    Tick,
    Trade,
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _round_tick(price: float, tick_size: float) -> float:
    return round(round(price / tick_size) * tick_size, 2)


class PaperOMS:
    """
    Realistic Paper Trading Order Management System:
    - Enforces NSE/BSE lot sizes & tick sizes
    - Fills MARKET orders against Bid/Ask + configurable slippage
    - Evaluates resting LIMIT / SL / SL-M orders on every incoming tick
    - Enforces margin requirements (MIS 5x equity, ~12% F&O margin, CNC 1x)
    - Deducts Indian statutory charges (Brokerage, STT, Exchange, SEBI, Stamp Duty, GST)
    """

    def __init__(self, initial_capital: float = 1_000_000.0, slippage_bps: float = 2.0):
        self.initial_capital = initial_capital
        self.cash_balance = initial_capital
        self.realized_pnl = 0.0
        self.total_charges = 0.0
        self.slippage_bps = slippage_bps

        self.orders: dict[str, Order] = {}
        self.trades: list[Trade] = []
        self.positions: dict[tuple[str, ProductType], Position] = {}
        self.latest_ticks: dict[str, Tick] = {}

        self.on_trade_callback: Optional[Callable[[Trade], None]] = None

    def reset(self, initial_capital: Optional[float] = None) -> None:
        if initial_capital is not None:
            self.initial_capital = initial_capital
        self.cash_balance = self.initial_capital
        self.realized_pnl = 0.0
        self.total_charges = 0.0
        self.orders.clear()
        self.trades.clear()
        self.positions.clear()

    def _margin_factor(self, instrument: Instrument, product: ProductType) -> float:
        if instrument.asset_class == AssetClass.EQUITY:
            return 0.20 if product == ProductType.MIS else 1.0  # 5x MIS, 1x CNC
        if instrument.asset_class in (AssetClass.FUTURES, AssetClass.INDEX):
            return 0.12 if product == ProductType.MIS else 0.15
        return 1.0

    def _used_margin(self) -> float:
        return sum(p.margin_used for p in self.positions.values() if p.quantity != 0)

    def _unrealized_pnl(self) -> float:
        return sum(p.unrealized_pnl for p in self.positions.values() if p.quantity != 0)

    def get_account_summary(self) -> AccountSummary:
        used = self._used_margin()
        unrealized = self._unrealized_pnl()
        equity = self.cash_balance + unrealized
        free = max(0.0, self.cash_balance - used)
        return AccountSummary(
            initial_capital=round(self.initial_capital, 2),
            cash_balance=round(self.cash_balance, 2),
            used_margin=round(used, 2),
            free_margin=round(free, 2),
            realized_pnl=round(self.realized_pnl, 2),
            unrealized_pnl=round(unrealized, 2),
            total_charges=round(self.total_charges, 2),
            equity=round(equity, 2),
            slippage_bps=self.slippage_bps,
        )

    def get_positions(self) -> list[Position]:
        return [p for p in self.positions.values() if p.quantity != 0]

    def get_orders(self) -> list[Order]:
        return list(reversed(list(self.orders.values())))

    def get_trades(self) -> list[Trade]:
        return list(reversed(self.trades))

    def place_order(self, req: PlaceOrderRequest) -> Order:
        inst = get_instrument(req.symbol)
        order_id = f"ORD-{uuid.uuid4().hex[:8].upper()}"

        if req.quantity % inst.lot_size != 0:
            order = Order(
                order_id=order_id,
                symbol=inst.symbol,
                side=req.side,
                order_type=req.order_type,
                product=req.product,
                quantity=req.quantity,
                price=req.price,
                trigger_price=req.trigger_price,
                status=OrderStatus.REJECTED,
                status_message=f"Quantity must be a multiple of lot size ({inst.lot_size})",
                tag=req.tag,
                created_at=_now_iso(),
            )
            self.orders[order_id] = order
            return order

        tick = self.latest_ticks.get(inst.symbol)
        if not tick:
            order = Order(
                order_id=order_id,
                symbol=inst.symbol,
                side=req.side,
                order_type=req.order_type,
                product=req.product,
                quantity=req.quantity,
                price=req.price,
                trigger_price=req.trigger_price,
                status=OrderStatus.REJECTED,
                status_message="No live tick available for symbol yet",
                tag=req.tag,
                created_at=_now_iso(),
            )
            self.orders[order_id] = order
            return order

        order = Order(
            order_id=order_id,
            symbol=inst.symbol,
            side=req.side,
            order_type=req.order_type,
            product=req.product,
            quantity=req.quantity,
            price=_round_tick(req.price, inst.tick_size) if req.price else None,
            trigger_price=_round_tick(req.trigger_price, inst.tick_size) if req.trigger_price else None,
            stop_loss=_round_tick(req.stop_loss, inst.tick_size) if req.stop_loss else None,
            take_profit=_round_tick(req.take_profit, inst.tick_size) if req.take_profit else None,
            status=OrderStatus.OPEN,
            status_message="Order accepted",
            tag=req.tag,
            created_at=_now_iso(),
        )
        self.orders[order_id] = order

        if req.order_type == OrderType.MARKET:
            self._try_fill_order(order, tick, inst)
        else:
            self._evaluate_pending_order(order, tick, inst)

        return order

    def cancel_order(self, order_id: str) -> Order:
        order = self.orders.get(order_id)
        if not order:
            raise ValueError(f"Order not found: {order_id}")
        if order.status == OrderStatus.OPEN:
            order.status = OrderStatus.CANCELLED
            order.status_message = "Cancelled by user"
        return order

    def update_sltp(
        self,
        symbol: str,
        product: ProductType,
        stop_loss: Optional[float] = None,
        take_profit: Optional[float] = None,
    ) -> Position:
        inst = get_instrument(symbol)
        key = (inst.symbol, product)
        pos = self.positions.get(key)
        if not pos or pos.quantity == 0:
            raise ValueError(f"No open {product.value} position for {inst.symbol}")
        pos.stop_loss = _round_tick(stop_loss, inst.tick_size) if stop_loss else None
        pos.take_profit = _round_tick(take_profit, inst.tick_size) if take_profit else None
        return pos

    def close_position(self, symbol: str, product: ProductType, tag: str = "CLOSE") -> Optional[Order]:
        key = (symbol.upper(), product)
        pos = self.positions.get(key)
        if not pos or pos.quantity == 0:
            return None
        side = Side.SELL if pos.quantity > 0 else Side.BUY
        return self.place_order(
            PlaceOrderRequest(
                symbol=symbol.upper(),
                side=side,
                order_type=OrderType.MARKET,
                product=product,
                quantity=abs(pos.quantity),
                tag=tag,
            )
        )

    def on_tick(self, tick: Tick) -> None:
        self.latest_ticks[tick.symbol] = tick
        inst = get_instrument(tick.symbol)

        # Update MTM and evaluate OMS-level Stop-Loss / Take-Profit for open positions
        for (sym, prod), pos in list(self.positions.items()):
            if sym != tick.symbol or pos.quantity == 0:
                continue
            pos.ltp = tick.ltp
            pos.unrealized_pnl = round((tick.ltp - pos.avg_price) * pos.quantity, 2)

            if pos.quantity > 0:
                if pos.stop_loss is not None and tick.bid <= pos.stop_loss:
                    self.close_position(sym, prod, tag="OMS:SL")
                elif pos.take_profit is not None and tick.bid >= pos.take_profit:
                    self.close_position(sym, prod, tag="OMS:TP")
            else:
                if pos.stop_loss is not None and tick.ask >= pos.stop_loss:
                    self.close_position(sym, prod, tag="OMS:SL")
                elif pos.take_profit is not None and tick.ask <= pos.take_profit:
                    self.close_position(sym, prod, tag="OMS:TP")

        # Evaluate open LIMIT / SL / SL-M orders
        for order in list(self.orders.values()):
            if order.symbol == tick.symbol and order.status == OrderStatus.OPEN:
                self._evaluate_pending_order(order, tick, inst)

    def _evaluate_pending_order(self, order: Order, tick: Tick, inst: Instrument) -> None:
        if order.order_type == OrderType.LIMIT and order.price is not None:
            if order.side == Side.BUY and tick.ask <= order.price:
                self._try_fill_order(order, tick, inst, forced_price=min(tick.ask, order.price))
            elif order.side == Side.SELL and tick.bid >= order.price:
                self._try_fill_order(order, tick, inst, forced_price=max(tick.bid, order.price))
        elif order.order_type == OrderType.SL_M and order.trigger_price is not None:
            if order.side == Side.BUY and tick.ask >= order.trigger_price:
                self._try_fill_order(order, tick, inst)
            elif order.side == Side.SELL and tick.bid <= order.trigger_price:
                self._try_fill_order(order, tick, inst)
        elif order.order_type == OrderType.SL and order.trigger_price is not None and order.price is not None:
            if order.side == Side.BUY and tick.ask >= order.trigger_price and tick.ask <= order.price:
                self._try_fill_order(order, tick, inst, forced_price=tick.ask)
            elif order.side == Side.SELL and tick.bid <= order.trigger_price and tick.bid >= order.price:
                self._try_fill_order(order, tick, inst, forced_price=tick.bid)

    def _try_fill_order(
        self,
        order: Order,
        tick: Tick,
        inst: Instrument,
        forced_price: Optional[float] = None,
    ) -> None:
        # Simulate realistic Bid/Ask + slippage
        if forced_price is not None:
            fill_price = _round_tick(forced_price, inst.tick_size)
        else:
            slip_mult = self.slippage_bps / 10_000.0
            if order.side == Side.BUY:
                fill_price = _round_tick(tick.ask * (1.0 + slip_mult), inst.tick_size)
            else:
                fill_price = _round_tick(tick.bid * (1.0 - slip_mult), inst.tick_size)

        charges = calculate_indian_charges(
            instrument=inst,
            side=order.side,
            product=order.product,
            quantity=order.quantity,
            price=fill_price,
        )

        # Check margin if opening/increasing position
        key = (inst.symbol, order.product)
        existing = self.positions.get(key)
        signed_qty = order.quantity if order.side == Side.BUY else -order.quantity
        cur_qty = existing.quantity if existing else 0
        new_qty = cur_qty + signed_qty

        margin_factor = self._margin_factor(inst, order.product)
        old_margin = existing.margin_used if existing else 0.0
        new_margin = abs(new_qty) * fill_price * margin_factor
        delta_margin = new_margin - old_margin

        if delta_margin > 0:
            free_margin = self.cash_balance - self._used_margin()
            if delta_margin + charges.total > free_margin:
                order.status = OrderStatus.REJECTED
                order.status_message = (
                    f"Insufficient margin: need ₹{delta_margin + charges.total:,.2f}, "
                    f"available ₹{free_margin:,.2f}"
                )
                return

        # Execute fill and update position + realized P&L
        realized = 0.0
        if existing is None or cur_qty == 0:
            self.positions[key] = Position(
                symbol=inst.symbol,
                product=order.product,
                quantity=new_qty,
                avg_price=fill_price,
                ltp=tick.ltp,
                unrealized_pnl=round((tick.ltp - fill_price) * new_qty, 2),
                realized_pnl=0.0,
                margin_used=round(new_margin, 2),
                stop_loss=order.stop_loss,
                take_profit=order.take_profit,
            )
        elif (cur_qty > 0 and signed_qty > 0) or (cur_qty < 0 and signed_qty < 0):
            # Adding to existing position
            total_cost = (abs(cur_qty) * existing.avg_price) + (abs(signed_qty) * fill_price)
            new_avg = total_cost / abs(new_qty)
            existing.quantity = new_qty
            existing.avg_price = round(new_avg, 2)
            existing.ltp = tick.ltp
            existing.unrealized_pnl = round((tick.ltp - existing.avg_price) * new_qty, 2)
            existing.margin_used = round(new_margin, 2)
            if order.stop_loss is not None:
                existing.stop_loss = order.stop_loss
            if order.take_profit is not None:
                existing.take_profit = order.take_profit
        else:
            # Reducing, closing, or flipping position
            closed_qty = min(abs(cur_qty), abs(signed_qty))
            if cur_qty > 0:
                realized = (fill_price - existing.avg_price) * closed_qty
            else:
                realized = (existing.avg_price - fill_price) * closed_qty

            existing.realized_pnl = round(existing.realized_pnl + realized, 2)
            existing.quantity = new_qty
            if new_qty == 0:
                existing.avg_price = 0.0
                existing.unrealized_pnl = 0.0
                existing.margin_used = 0.0
                existing.stop_loss = None
                existing.take_profit = None
            else:
                if (cur_qty > 0 and new_qty < 0) or (cur_qty < 0 and new_qty > 0):
                    # Flipped direction
                    existing.avg_price = fill_price
                    existing.stop_loss = order.stop_loss
                    existing.take_profit = order.take_profit
                existing.margin_used = round(abs(new_qty) * existing.avg_price * margin_factor, 2)
                existing.ltp = tick.ltp
                existing.unrealized_pnl = round((tick.ltp - existing.avg_price) * new_qty, 2)

        self.realized_pnl = round(self.realized_pnl + realized, 2)
        self.total_charges = round(self.total_charges + charges.total, 2)
        self.cash_balance = round(self.cash_balance + realized - charges.total, 2)

        now_iso = _now_iso()
        order.status = OrderStatus.FILLED
        order.filled_price = fill_price
        order.charges = charges
        order.filled_at = now_iso
        order.status_message = f"Filled @ ₹{fill_price:,.2f}"

        trade = Trade(
            trade_id=f"TRD-{uuid.uuid4().hex[:8].upper()}",
            order_id=order.order_id,
            symbol=inst.symbol,
            side=order.side,
            product=order.product,
            quantity=order.quantity,
            price=fill_price,
            charges=charges,
            realized_pnl=round(realized, 2),
            tag=order.tag,
            timestamp=now_iso,
            chart_time=tick.timestamp,
        )
        self.trades.append(trade)
        if self.on_trade_callback:
            self.on_trade_callback(trade)
