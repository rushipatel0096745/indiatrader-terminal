from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .algo_engine import AlgoRunner
from .backtester import run_backtest
from .instruments import INSTRUMENTS
from .market_engine import MarketEngine
from .models import (
    BacktestRequest,
    Candle,
    PlaceOrderRequest,
    ProductType,
    Tick,
    UpdateSltpRequest,
)
from .paper_oms import PaperOMS

oms = PaperOMS(initial_capital=1_000_000.0, slippage_bps=2.0)
market = MarketEngine()
algo_runner = AlgoRunner(oms)


class ConnectionManager:
    def __init__(self) -> None:
        self.clients: list[WebSocket] = []

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.clients.append(ws)

    def disconnect(self, ws: WebSocket) -> None:
        if ws in self.clients:
            self.clients.remove(ws)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in self.clients:
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


ws_manager = ConnectionManager()


async def _on_tick(tick: Tick) -> None:
    oms.on_tick(tick)
    algo_runner.on_tick(tick)
    await ws_manager.broadcast(
        {
            "type": "tick",
            "tick": tick.model_dump(),
            "account": oms.get_account_summary().model_dump(),
            "positions": [p.model_dump() for p in oms.get_positions()],
        }
    )


async def _on_bar(symbol: str, timeframe: str, bar: Candle) -> None:
    algo_runner.on_bar(symbol, timeframe, bar)
    await ws_manager.broadcast(
        {
            "type": "bar",
            "symbol": symbol,
            "timeframe": timeframe,
            "bar": bar.model_dump(),
            "algo": algo_runner.status().model_dump(),
        }
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    await market.initialize()
    for tick in market.latest_ticks.values():
        oms.on_tick(tick)
    market.add_tick_listener(_on_tick)
    market.add_bar_listener(_on_bar)
    loop_task = asyncio.create_task(market.run_loop())
    try:
        yield
    finally:
        loop_task.cancel()


app = FastAPI(title="IndiaTrader MT5-Style Paper & Algo Terminal", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/instruments")
def list_instruments():
    return {
        "instruments": [inst.model_dump() for inst in INSTRUMENTS.values()],
        "ticks": {sym: t.model_dump() for sym, t in market.latest_ticks.items()},
    }


@app.get("/api/candles/{symbol}")
async def get_candles(symbol: str, timeframe: str = "1m"):
    try:
        market.active_symbol = symbol.upper()
        market.active_timeframe = timeframe
        candles = await market.get_candles(symbol, timeframe)
        return {"symbol": symbol.upper(), "timeframe": timeframe, "candles": [c.model_dump() for c in candles]}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


class ReplayRequest(BaseModel):
    symbol: str
    timeframe: str = "1m"
    mode: str = "REPLAY"  # "REPLAY" | "LIVE_SIM"
    playing: bool = True
    speed: int = 1


@app.post("/api/market/control")
async def control_market(req: ReplayRequest):
    market.speed = max(1, min(20, req.speed))
    market.playing = req.playing
    if req.mode == "REPLAY":
        candles = market.start_replay(req.symbol, req.timeframe)
        return {
            "mode": market.mode,
            "playing": market.playing,
            "speed": market.speed,
            "candles": [c.model_dump() for c in candles],
        }
    market.set_live_sim()
    candles = await market.get_candles(req.symbol, req.timeframe)
    return {
        "mode": market.mode,
        "playing": market.playing,
        "speed": market.speed,
        "candles": [c.model_dump() for c in candles],
    }


@app.post("/api/market/playback")
def set_playback(playing: Optional[bool] = None, speed: Optional[int] = None):
    if playing is not None:
        market.playing = playing
    if speed is not None:
        market.speed = max(1, min(20, speed))
    return {"mode": market.mode, "playing": market.playing, "speed": market.speed}


@app.get("/api/account")
def get_account():
    return {
        "account": oms.get_account_summary().model_dump(),
        "positions": [p.model_dump() for p in oms.get_positions()],
        "orders": [o.model_dump() for o in oms.get_orders()],
        "trades": [t.model_dump() for t in oms.get_trades()],
    }


@app.post("/api/account/reset")
def reset_account(capital: float = 1_000_000.0):
    oms.reset(capital)
    return {"account": oms.get_account_summary().model_dump()}


@app.post("/api/orders")
def place_order(req: PlaceOrderRequest):
    try:
        order = oms.place_order(req)
        return {
            "order": order.model_dump(),
            "account": oms.get_account_summary().model_dump(),
            "positions": [p.model_dump() for p in oms.get_positions()],
            "orders": [o.model_dump() for o in oms.get_orders()],
            "trades": [t.model_dump() for t in oms.get_trades()],
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.delete("/api/orders/{order_id}")
def cancel_order(order_id: str):
    try:
        order = oms.cancel_order(order_id)
        return {"order": order.model_dump(), "orders": [o.model_dump() for o in oms.get_orders()]}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.post("/api/positions/{symbol}/close")
def close_position(symbol: str, product: ProductType = ProductType.MIS):
    order = oms.close_position(symbol, product)
    return {
        "order": order.model_dump() if order else None,
        "account": oms.get_account_summary().model_dump(),
        "positions": [p.model_dump() for p in oms.get_positions()],
        "orders": [o.model_dump() for o in oms.get_orders()],
        "trades": [t.model_dump() for t in oms.get_trades()],
    }


@app.get("/api/algos")
def list_algos():
    return {"algos": [a.model_dump() for a in algo_runner.list_algos()], "status": algo_runner.status().model_dump()}


class StartAlgoRequest(BaseModel):
    algo_id: str
    symbol: str
    timeframe: str = "1m"
    params: dict[str, Any] = {}


@app.post("/api/algos/start")
async def start_algo(req: StartAlgoRequest):
    try:
        history = await market.get_candles(req.symbol, req.timeframe)
        status = algo_runner.start(req.algo_id, req.symbol, req.timeframe, req.params, history)
        return {"status": status.model_dump()}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/positions/{symbol}/sltp")
def update_position_sltp(symbol: str, req: UpdateSltpRequest):
    try:
        pos = oms.update_sltp(symbol, req.product, req.stop_loss, req.take_profit)
        return {
            "position": pos.model_dump(),
            "positions": [p.model_dump() for p in oms.get_positions()],
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/backtest")
async def backtest_algo(req: BacktestRequest):
    try:
        candles = await market.get_candles(req.symbol, req.timeframe)
        result = run_backtest(
            algo_id=req.algo_id,
            symbol=req.symbol,
            timeframe=req.timeframe,
            candles=candles,
            params=req.params,
            initial_capital=req.initial_capital,
            slippage_bps=req.slippage_bps,
        )
        return result.model_dump()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/algos/stop")
def stop_algo():
    return {"status": algo_runner.stop().model_dump()}


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws_manager.connect(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(ws)
