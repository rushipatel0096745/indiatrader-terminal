from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


class Exchange(str, Enum):
    NSE = "NSE"
    BSE = "BSE"
    NFO = "NFO"  # NSE F&O
    BFO = "BFO"  # BSE F&O
    GLOBAL = "GLOBAL"  # Future expansion (NASDAQ, NYSE, CME, etc.)


class AssetClass(str, Enum):
    INDEX = "INDEX"
    EQUITY = "EQUITY"
    FUTURES = "FUTURES"
    OPTIONS = "OPTIONS"


class Side(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(str, Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    SL = "SL"
    SL_M = "SL-M"


class ProductType(str, Enum):
    MIS = "MIS"    # Intraday (margin leverage)
    CNC = "CNC"    # Equity delivery (full cash)
    NRML = "NRML"  # F&O carryforward


class OrderStatus(str, Enum):
    OPEN = "OPEN"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"


class Instrument(BaseModel):
    symbol: str
    name: str
    exchange: Exchange
    asset_class: AssetClass
    currency: str = "INR"
    timezone: str = "Asia/Kolkata"
    tick_size: float = 0.05
    lot_size: int = 1
    yf_ticker: Optional[str] = None
    underlying: Optional[str] = None
    base_price: float = 1000.0
    tradable: bool = True  # Spot indices can be charted; F&O/Equities are directly tradable


class Tick(BaseModel):
    symbol: str
    timestamp: int  # Unix seconds
    ltp: float
    bid: float
    ask: float
    volume: int = 0
    change: float = 0.0
    change_pct: float = 0.0


class Candle(BaseModel):
    time: int  # Unix seconds (TradingView Lightweight Charts format)
    open: float
    high: float
    low: float
    close: float
    volume: int = 0


class ChargesBreakdown(BaseModel):
    brokerage: float = 0.0
    stt: float = 0.0
    exchange_txn: float = 0.0
    sebi_fee: float = 0.0
    stamp_duty: float = 0.0
    gst: float = 0.0
    total: float = 0.0


class PlaceOrderRequest(BaseModel):
    symbol: str
    side: Side
    order_type: OrderType = OrderType.MARKET
    product: ProductType = ProductType.MIS
    quantity: int = Field(gt=0)
    price: Optional[float] = None
    trigger_price: Optional[float] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    tag: str = "MANUAL"


class Order(BaseModel):
    order_id: str
    symbol: str
    side: Side
    order_type: OrderType
    product: ProductType
    quantity: int
    price: Optional[float] = None
    trigger_price: Optional[float] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    filled_price: Optional[float] = None
    status: OrderStatus
    status_message: str = ""
    tag: str = "MANUAL"
    charges: ChargesBreakdown = Field(default_factory=ChargesBreakdown)
    created_at: str
    filled_at: Optional[str] = None


class Trade(BaseModel):
    trade_id: str
    order_id: str
    symbol: str
    side: Side
    product: ProductType
    quantity: int
    price: float
    charges: ChargesBreakdown
    realized_pnl: float = 0.0
    tag: str = "MANUAL"
    timestamp: str
    chart_time: int


class Position(BaseModel):
    symbol: str
    product: ProductType
    quantity: int  # +ve = LONG, -ve = SHORT
    avg_price: float
    ltp: float
    unrealized_pnl: float
    realized_pnl: float
    margin_used: float
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None


class AccountSummary(BaseModel):
    initial_capital: float
    cash_balance: float
    used_margin: float
    free_margin: float
    realized_pnl: float
    unrealized_pnl: float
    total_charges: float
    equity: float
    slippage_bps: float = 2.0


class AlgoInfo(BaseModel):
    id: str
    name: str
    description: str
    params: dict[str, Any]


class AlgoStatus(BaseModel):
    running: bool
    algo_id: Optional[str] = None
    symbol: Optional[str] = None
    timeframe: str = "1m"
    params: dict[str, Any] = Field(default_factory=dict)
    logs: list[str] = Field(default_factory=list)


class UpdateSltpRequest(BaseModel):
    product: ProductType = ProductType.MIS
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None


class EquityPoint(BaseModel):
    time: int
    equity: float
    drawdown_pct: float


class BacktestRequest(BaseModel):
    algo_id: str
    symbol: str
    timeframe: str = "1m"
    params: dict[str, Any] = Field(default_factory=dict)
    initial_capital: float = 1_000_000.0
    slippage_bps: float = 2.0


class BacktestResult(BaseModel):
    algo_id: str
    symbol: str
    timeframe: str
    params: dict[str, Any]
    candles_tested: int
    initial_capital: float
    final_equity: float
    net_pnl: float
    gross_pnl: float
    total_charges: float
    return_pct: float
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate_pct: float
    profit_factor: float
    max_drawdown: float
    max_drawdown_pct: float
    sharpe_ratio: float
    equity_curve: list[EquityPoint]
    trades: list[Trade]
    logs: list[str]

