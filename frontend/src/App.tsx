import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Activity,
  BarChart3,
  Bot,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  TrendingUp,
  X,
} from 'lucide-react'
import { ChartPanel } from './components/ChartPanel'
import { EquityCurveChart } from './components/EquityCurveChart'
import type {
  AccountSummary,
  AlgoInfo,
  AlgoStatus,
  BacktestResult,
  Candle,
  Instrument,
  Order,
  Position,
  Tick,
  Trade,
} from './types'

const TIMEFRAMES = ['1m', '5m', '15m', '1h', '1d']
const SPEEDS = [1, 2, 5, 10, 20]

function fmtINR(n: number) {
  return n.toLocaleString('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })
}

export default function App() {
  const [instruments, setInstruments] = useState<Instrument[]>([])
  const [ticks, setTicks] = useState<Record<string, Tick>>({})
  const [activeSymbol, setActiveSymbol] = useState('NIFTY50')
  const [timeframe, setTimeframe] = useState('1m')
  const [candles, setCandles] = useState<Candle[]>([])
  const [watchFilter, setWatchFilter] = useState<'ALL' | 'INDEX' | 'FUTURES' | 'EQUITY'>('ALL')

  const [mode, setMode] = useState<'LIVE_SIM' | 'REPLAY'>('LIVE_SIM')
  const [playing, setPlaying] = useState(true)
  const [speed, setSpeed] = useState(1)

  const [account, setAccount] = useState<AccountSummary | null>(null)
  const [positions, setPositions] = useState<Position[]>([])
  const [orders, setOrders] = useState<Order[]>([])
  const [trades, setTrades] = useState<Trade[]>([])

  // Right panel state
  const [rightTab, setRightTab] = useState<'TRADE' | 'ALGO'>('TRADE')
  const [side, setSide] = useState<'BUY' | 'SELL'>('BUY')
  const [orderType, setOrderType] = useState<'MARKET' | 'LIMIT' | 'SL-M'>('MARKET')
  const [product, setProduct] = useState<'MIS' | 'CNC' | 'NRML'>('MIS')
  const [lots, setLots] = useState(1)
  const [limitPrice, setLimitPrice] = useState('')
  const [triggerPrice, setTriggerPrice] = useState('')
  const [stopLoss, setStopLoss] = useState('')
  const [takeProfit, setTakeProfit] = useState('')
  const [orderFeedback, setOrderFeedback] = useState<string | null>(null)

  // Algo & Backtest state
  const [algos, setAlgos] = useState<AlgoInfo[]>([])
  const [selectedAlgoId, setSelectedAlgoId] = useState('ema_rsi')
  const [algoParams, setAlgoParams] = useState<Record<string, number>>({})
  const [algoStatus, setAlgoStatus] = useState<AlgoStatus>({
    running: false,
    timeframe: '1m',
    params: {},
    logs: [],
  })
  const [backtestResult, setBacktestResult] = useState<BacktestResult | null>(null)
  const [backtestLoading, setBacktestLoading] = useState(false)

  // Bottom panel tab
  const [bottomTab, setBottomTab] = useState<'POSITIONS' | 'ORDERS' | 'TRADES' | 'BACKTEST'>('POSITIONS')

  const activeSymRef = useRef(activeSymbol)
  const timeframeRef = useRef(timeframe)
  activeSymRef.current = activeSymbol
  timeframeRef.current = timeframe

  const activeInst = useMemo(
    () => instruments.find((i) => i.symbol === activeSymbol),
    [instruments, activeSymbol],
  )
  const activeTick = ticks[activeSymbol]

  // Initial load
  useEffect(() => {
    async function loadAll() {
      const [instRes, accRes, algoRes] = await Promise.all([
        fetch('/api/instruments').then((r) => r.json()),
        fetch('/api/account').then((r) => r.json()),
        fetch('/api/algos').then((r) => r.json()),
      ])
      setInstruments(instRes.instruments)
      setTicks(instRes.ticks)
      setAccount(accRes.account)
      setPositions(accRes.positions)
      setOrders(accRes.orders)
      setTrades(accRes.trades)
      setAlgos(algoRes.algos)
      setAlgoStatus(algoRes.status)
      if (algoRes.algos.length > 0) {
        setSelectedAlgoId(algoRes.algos[0].id)
        setAlgoParams(algoRes.algos[0].params)
      }
    }
    loadAll()
  }, [])

  // Load candles on symbol or timeframe change
  useEffect(() => {
    fetch(`/api/candles/${activeSymbol}?timeframe=${timeframe}`)
      .then((r) => r.json())
      .then((data) => setCandles(data.candles || []))
  }, [activeSymbol, timeframe])

  // WebSocket stream
  useEffect(() => {
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const ws = new WebSocket(`${proto}//${window.location.host}/ws`)

    ws.onmessage = (evt) => {
      const msg = JSON.parse(evt.data)
      if (msg.type === 'tick') {
        const t: Tick = msg.tick
        setTicks((prev) => ({ ...prev, [t.symbol]: t }))
        setAccount(msg.account)
        setPositions(msg.positions)
      } else if (msg.type === 'bar') {
        if (msg.symbol === activeSymRef.current && msg.timeframe === timeframeRef.current) {
          const bar: Candle = msg.bar
          setCandles((prev) => {
            if (!prev.length) return [bar]
            const last = prev[prev.length - 1]
            if (bar.time === last.time) {
              return [...prev.slice(0, -1), bar]
            }
            if (bar.time > last.time) {
              return [...prev.slice(-399), bar]
            }
            return prev
          })
        }
        if (msg.algo) setAlgoStatus(msg.algo)
      }
    }

    return () => ws.close()
  }, [])

  // Poll orders/trades periodically when algo is running so table stays fresh
  useEffect(() => {
    if (!algoStatus.running) return
    const id = setInterval(() => {
      fetch('/api/account')
        .then((r) => r.json())
        .then((d) => {
          setOrders(d.orders)
          setTrades(d.trades)
        })
    }, 1500)
    return () => clearInterval(id)
  }, [algoStatus.running])

  async function refreshAccount() {
    const d = await fetch('/api/account').then((r) => r.json())
    setAccount(d.account)
    setPositions(d.positions)
    setOrders(d.orders)
    setTrades(d.trades)
  }

  async function handleOrderSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (!activeInst) return
    setOrderFeedback(null)
    const qty = Math.max(1, lots) * activeInst.lot_size
    const body = {
      symbol: activeSymbol,
      side,
      order_type: orderType,
      product,
      quantity: qty,
      price: orderType === 'LIMIT' ? Number(limitPrice) : null,
      trigger_price: orderType === 'SL-M' ? Number(triggerPrice) : null,
      stop_loss: stopLoss ? Number(stopLoss) : null,
      take_profit: takeProfit ? Number(takeProfit) : null,
      tag: 'MANUAL',
    }
    const res = await fetch('/api/orders', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }).then((r) => r.json())

    setAccount(res.account)
    setPositions(res.positions)
    setOrders(res.orders)
    setTrades(res.trades)
    if (res.order) {
      setOrderFeedback(`${res.order.status}: ${res.order.status_message}`)
    }
  }

  async function handleClearSltp(sym: string, prod: string) {
    const res = await fetch(`/api/positions/${sym}/sltp`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ product: prod, stop_loss: null, take_profit: null }),
    }).then((r) => r.json())
    if (res.positions) setPositions(res.positions)
  }

  async function handleClosePosition(sym: string, prod: string) {
    const res = await fetch(`/api/positions/${sym}/close?product=${prod}`, {
      method: 'POST',
    }).then((r) => r.json())
    setAccount(res.account)
    setPositions(res.positions)
    setOrders(res.orders)
    setTrades(res.trades)
  }

  async function handleCancelOrder(orderId: string) {
    const res = await fetch(`/api/orders/${orderId}`, { method: 'DELETE' }).then((r) => r.json())
    setOrders(res.orders)
  }

  async function handleModeSwitch(newMode: 'LIVE_SIM' | 'REPLAY') {
    setMode(newMode)
    setPlaying(true)
    const res = await fetch('/api/market/control', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        symbol: activeSymbol,
        timeframe,
        mode: newMode,
        playing: true,
        speed,
      }),
    }).then((r) => r.json())
    setCandles(res.candles || [])
  }

  async function handlePlayback(nextPlaying: boolean, nextSpeed: number) {
    setPlaying(nextPlaying)
    setSpeed(nextSpeed)
    await fetch(`/api/market/playback?playing=${nextPlaying}&speed=${nextSpeed}`, {
      method: 'POST',
    })
  }

  async function handleResetAccount() {
    await fetch('/api/account/reset', { method: 'POST' })
    await refreshAccount()
  }

  async function handleStartAlgo() {
    const res = await fetch('/api/algos/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        algo_id: selectedAlgoId,
        symbol: activeSymbol,
        timeframe,
        params: algoParams,
      }),
    }).then((r) => r.json())
    setAlgoStatus(res.status)
  }

  async function handleStopAlgo() {
    const res = await fetch('/api/algos/stop', { method: 'POST' }).then((r) => r.json())
    setAlgoStatus(res.status)
  }

  async function handleRunBacktest() {
    setBacktestLoading(true)
    try {
      const res = await fetch('/api/backtest', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          algo_id: selectedAlgoId,
          symbol: activeSymbol,
          timeframe,
          params: algoParams,
          initial_capital: 1_000_000,
          slippage_bps: 2.0,
        }),
      }).then((r) => r.json())
      setBacktestResult(res)
      setBottomTab('BACKTEST')
    } finally {
      setBacktestLoading(false)
    }
  }

  const filteredInstruments = instruments.filter((inst) =>
    watchFilter === 'ALL' ? true : inst.asset_class === watchFilter,
  )

  const totalPnl = account ? account.realized_pnl + account.unrealized_pnl : 0

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100vh', width: '100vw' }}>
      {/* TOP BAR */}
      <header
        style={{
          height: 46,
          background: '#131722',
          borderBottom: '1px solid #252b3b',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          padding: '0 14px',
          flexShrink: 0,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 7, fontWeight: 700, fontSize: 14 }}>
            <TrendingUp size={17} color="#00c087" />
            <span>IndiaTrader</span>
            <span
              style={{
                fontSize: 10,
                padding: '2px 6px',
                borderRadius: 4,
                background: '#1e293b',
                color: '#38bdf8',
              }}
            >
              PAPER MT5
            </span>
          </div>

          <div style={{ display: 'flex', gap: 4 }}>
            {TIMEFRAMES.map((tf) => (
              <button
                key={tf}
                className={`btn ${timeframe === tf ? 'btn-primary' : ''}`}
                style={{ padding: '4px 8px' }}
                onClick={() => setTimeframe(tf)}
              >
                {tf}
              </button>
            ))}
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginLeft: 8 }}>
            <button
              className={`btn ${mode === 'LIVE_SIM' ? 'btn-primary' : ''}`}
              style={{ padding: '4px 9px' }}
              onClick={() => handleModeSwitch('LIVE_SIM')}
            >
              <Activity size={13} /> Live Sim
            </button>
            <button
              className={`btn ${mode === 'REPLAY' ? 'btn-primary' : ''}`}
              style={{ padding: '4px 9px' }}
              onClick={() => handleModeSwitch('REPLAY')}
              title="Replay historical bars tick-by-tick"
            >
              <RotateCcw size={13} /> Replay
            </button>
            <button
              className="btn"
              style={{ padding: '4px 8px' }}
              onClick={() => handlePlayback(!playing, speed)}
            >
              {playing ? <Pause size={13} /> : <Play size={13} />}
            </button>
            <select
              className="select"
              style={{ width: 64, padding: '4px 6px' }}
              value={speed}
              onChange={(e) => handlePlayback(playing, Number(e.target.value))}
            >
              {SPEEDS.map((s) => (
                <option key={s} value={s}>
                  {s}x
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Account Summary Strip */}
        {account && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 18, fontSize: 12 }}>
            <div>
              <span style={{ color: '#8492a6', marginRight: 5 }}>Equity:</span>
              <span className="mono" style={{ fontWeight: 700 }}>
                ₹{fmtINR(account.equity)}
              </span>
            </div>
            <div>
              <span style={{ color: '#8492a6', marginRight: 5 }}>Free Margin:</span>
              <span className="mono">₹{fmtINR(account.free_margin)}</span>
            </div>
            <div>
              <span style={{ color: '#8492a6', marginRight: 5 }}>Net P&L:</span>
              <span
                className="mono"
                style={{ fontWeight: 700, color: totalPnl >= 0 ? '#00c087' : '#f6465d' }}
              >
                {totalPnl >= 0 ? '+' : ''}₹{fmtINR(totalPnl)}
              </span>
            </div>
            <div>
              <span style={{ color: '#8492a6', marginRight: 5 }}>Charges:</span>
              <span className="mono" style={{ color: '#f59e0b' }}>
                ₹{fmtINR(account.total_charges)}
              </span>
            </div>
            <button className="btn" style={{ padding: '4px 8px' }} onClick={handleResetAccount} title="Reset ₹10L Paper Account">
              <RefreshCw size={12} /> Reset
            </button>
          </div>
        )}
      </header>

      {/* MAIN WORKSPACE */}
      <div style={{ display: 'flex', flex: 1, minHeight: 0 }}>
        {/* LEFT: MARKET WATCH */}
        <aside
          style={{
            width: 255,
            background: '#131722',
            borderRight: '1px solid #252b3b',
            display: 'flex',
            flexDirection: 'column',
            flexShrink: 0,
          }}
        >
          <div style={{ padding: '8px 10px', borderBottom: '1px solid #252b3b' }}>
            <div style={{ fontWeight: 600, fontSize: 12, marginBottom: 6 }}>Market Watch (NSE / BSE)</div>
            <div style={{ display: 'flex', gap: 4 }}>
              {(['ALL', 'INDEX', 'FUTURES', 'EQUITY'] as const).map((f) => (
                <button
                  key={f}
                  className={`btn ${watchFilter === f ? 'btn-primary' : ''}`}
                  style={{ padding: '3px 6px', fontSize: 10 }}
                  onClick={() => setWatchFilter(f)}
                >
                  {f}
                </button>
              ))}
            </div>
          </div>
          <div style={{ flex: 1, overflowY: 'auto' }}>
            {filteredInstruments.map((inst) => {
              const t = ticks[inst.symbol]
              const isSelected = inst.symbol === activeSymbol
              const up = (t?.change_pct ?? 0) >= 0
              return (
                <div
                  key={inst.symbol}
                  onClick={() => setActiveSymbol(inst.symbol)}
                  style={{
                    padding: '8px 10px',
                    borderBottom: '1px solid #1b202e',
                    cursor: 'pointer',
                    background: isSelected ? '#1e2536' : 'transparent',
                    borderLeft: isSelected ? '3px solid #2962ff' : '3px solid transparent',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <span style={{ fontWeight: 600, fontSize: 12 }}>{inst.symbol}</span>
                    <span className="mono" style={{ fontWeight: 600, color: up ? '#00c087' : '#f6465d' }}>
                      {t ? fmtINR(t.ltp) : '—'}
                    </span>
                  </div>
                  <div
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      fontSize: 10,
                      color: '#8492a6',
                      marginTop: 2,
                    }}
                  >
                    <span>
                      {inst.exchange} • Lot {inst.lot_size}
                    </span>
                    <span className="mono" style={{ color: up ? '#00c087' : '#f6465d' }}>
                      {t ? `${up ? '+' : ''}${t.change_pct.toFixed(2)}%` : ''}
                    </span>
                  </div>
                </div>
              )
            })}
          </div>
        </aside>

        {/* CENTER: CHART + BOTTOM TERMINAL */}
        <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minWidth: 0 }}>
          <div style={{ flex: 1, minHeight: 260 }}>
            <ChartPanel symbol={activeSymbol} timeframe={timeframe} candles={candles} trades={trades} />
          </div>

          {/* BOTTOM TERMINAL */}
          <div
            style={{
              height: 225,
              background: '#131722',
              borderTop: '1px solid #252b3b',
              display: 'flex',
              flexDirection: 'column',
              flexShrink: 0,
            }}
          >
            <div
              style={{
                display: 'flex',
                gap: 6,
                padding: '6px 10px',
                borderBottom: '1px solid #252b3b',
                alignItems: 'center',
              }}
            >
              <button
                className={`btn ${bottomTab === 'POSITIONS' ? 'btn-primary' : ''}`}
                style={{ padding: '4px 10px' }}
                onClick={() => setBottomTab('POSITIONS')}
              >
                Positions ({positions.length})
              </button>
              <button
                className={`btn ${bottomTab === 'ORDERS' ? 'btn-primary' : ''}`}
                style={{ padding: '4px 10px' }}
                onClick={() => setBottomTab('ORDERS')}
              >
                Orders ({orders.length})
              </button>
              <button
                className={`btn ${bottomTab === 'TRADES' ? 'btn-primary' : ''}`}
                style={{ padding: '4px 10px' }}
                onClick={() => setBottomTab('TRADES')}
              >
                Trade History ({trades.length})
              </button>
              <button
                className={`btn ${bottomTab === 'BACKTEST' ? 'btn-primary' : ''}`}
                style={{ padding: '4px 10px' }}
                onClick={() => setBottomTab('BACKTEST')}
              >
                <BarChart3 size={12} /> Backtest & Equity Curve
              </button>
            </div>

            <div style={{ flex: 1, overflowY: 'auto' }}>
              {bottomTab === 'POSITIONS' && (
                <table>
                  <thead>
                    <tr>
                      <th>Symbol</th>
                      <th>Product</th>
                      <th>Qty</th>
                      <th>Avg Price</th>
                      <th>LTP</th>
                      <th>SL / TP</th>
                      <th>Margin</th>
                      <th>Unrealized P&L</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {positions.length === 0 ? (
                      <tr>
                        <td colSpan={9} style={{ color: '#8492a6', textAlign: 'center', padding: 24 }}>
                          No open positions. Place a paper trade or start an algo.
                        </td>
                      </tr>
                    ) : (
                      positions.map((p) => (
                        <tr key={`${p.symbol}-${p.product}`}>
                          <td style={{ fontWeight: 600 }}>{p.symbol}</td>
                          <td>{p.product}</td>
                          <td className="mono" style={{ color: p.quantity > 0 ? '#00c087' : '#f6465d', fontWeight: 600 }}>
                            {p.quantity}
                          </td>
                          <td className="mono">₹{fmtINR(p.avg_price)}</td>
                          <td className="mono">₹{fmtINR(p.ltp)}</td>
                          <td className="mono" style={{ fontSize: 11 }}>
                            <span style={{ color: '#f6465d' }}>{p.stop_loss ? fmtINR(p.stop_loss) : '—'}</span>
                            {' / '}
                            <span style={{ color: '#00c087' }}>{p.take_profit ? fmtINR(p.take_profit) : '—'}</span>
                            {(p.stop_loss || p.take_profit) && (
                              <button
                                className="btn"
                                style={{ padding: '1px 4px', marginLeft: 6, fontSize: 10 }}
                                onClick={() => handleClearSltp(p.symbol, p.product)}
                                title="Clear SL/TP"
                              >
                                ×
                              </button>
                            )}
                          </td>
                          <td className="mono">₹{fmtINR(p.margin_used)}</td>
                          <td
                            className="mono"
                            style={{ fontWeight: 700, color: p.unrealized_pnl >= 0 ? '#00c087' : '#f6465d' }}
                          >
                            {p.unrealized_pnl >= 0 ? '+' : ''}₹{fmtINR(p.unrealized_pnl)}
                          </td>
                          <td>
                            <button
                              className="btn btn-sell"
                              style={{ padding: '2px 8px', fontSize: 11 }}
                              onClick={() => handleClosePosition(p.symbol, p.product)}
                            >
                              Close
                            </button>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              )}

              {bottomTab === 'ORDERS' && (
                <table>
                  <thead>
                    <tr>
                      <th>Order ID</th>
                      <th>Symbol</th>
                      <th>Side</th>
                      <th>Type</th>
                      <th>Qty</th>
                      <th>Fill / Price</th>
                      <th>Status</th>
                      <th>Tag</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {orders.map((o) => (
                      <tr key={o.order_id}>
                        <td className="mono" style={{ color: '#8492a6' }}>{o.order_id}</td>
                        <td style={{ fontWeight: 600 }}>{o.symbol}</td>
                        <td style={{ color: o.side === 'BUY' ? '#00c087' : '#f6465d', fontWeight: 600 }}>{o.side}</td>
                        <td>{o.order_type}</td>
                        <td className="mono">{o.quantity}</td>
                        <td className="mono">₹{fmtINR(o.filled_price ?? o.price ?? o.trigger_price ?? 0)}</td>
                        <td>{o.status}</td>
                        <td style={{ color: '#8492a6' }}>{o.tag}</td>
                        <td>
                          {o.status === 'OPEN' && (
                            <button className="btn" style={{ padding: '2px 6px' }} onClick={() => handleCancelOrder(o.order_id)}>
                              <X size={12} /> Cancel
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}

              {bottomTab === 'TRADES' && (
                <table>
                  <thead>
                    <tr>
                      <th>Trade ID</th>
                      <th>Symbol</th>
                      <th>Side</th>
                      <th>Qty</th>
                      <th>Price</th>
                      <th>Charges (STT+GST+Brok)</th>
                      <th>Realized P&L</th>
                      <th>Tag</th>
                    </tr>
                  </thead>
                  <tbody>
                    {trades.map((t) => (
                      <tr key={t.trade_id}>
                        <td className="mono" style={{ color: '#8492a6' }}>{t.trade_id}</td>
                        <td style={{ fontWeight: 600 }}>{t.symbol}</td>
                        <td style={{ color: t.side === 'BUY' ? '#00c087' : '#f6465d', fontWeight: 600 }}>{t.side}</td>
                        <td className="mono">{t.quantity}</td>
                        <td className="mono">₹{fmtINR(t.price)}</td>
                        <td className="mono" style={{ color: '#f59e0b' }}>₹{fmtINR(t.charges.total)}</td>
                        <td
                          className="mono"
                          style={{
                            fontWeight: 700,
                            color: t.realized_pnl === 0 ? '#8492a6' : t.realized_pnl > 0 ? '#00c087' : '#f6465d',
                          }}
                        >
                          {t.realized_pnl >= 0 ? '+' : ''}₹{fmtINR(t.realized_pnl)}
                        </td>
                        <td style={{ color: '#8492a6' }}>{t.tag}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}

              {bottomTab === 'BACKTEST' && (
                <div style={{ display: 'flex', height: '100%', padding: 10, gap: 12 }}>
                  {!backtestResult ? (
                    <div style={{ margin: 'auto', color: '#8492a6', textAlign: 'center' }}>
                      Open the <strong>Algo Bot</strong> tab on the right and click <strong>Run Fast Backtest</strong> to see the equity curve and stats.
                    </div>
                  ) : (
                    <>
                      <div
                        style={{
                          width: 280,
                          display: 'grid',
                          gridTemplateColumns: '1fr 1fr',
                          gap: 6,
                          alignContent: 'start',
                          flexShrink: 0,
                        }}
                      >
                        <div style={{ background: '#0b0e14', padding: '6px 8px', borderRadius: 5, border: '1px solid #252b3b' }}>
                          <div style={{ fontSize: 10, color: '#8492a6' }}>Net P&L ({backtestResult.return_pct}%)</div>
                          <div
                            className="mono"
                            style={{ fontWeight: 700, color: backtestResult.net_pnl >= 0 ? '#00c087' : '#f6465d' }}
                          >
                            {backtestResult.net_pnl >= 0 ? '+' : ''}₹{fmtINR(backtestResult.net_pnl)}
                          </div>
                        </div>
                        <div style={{ background: '#0b0e14', padding: '6px 8px', borderRadius: 5, border: '1px solid #252b3b' }}>
                          <div style={{ fontSize: 10, color: '#8492a6' }}>Win Rate</div>
                          <div className="mono" style={{ fontWeight: 700 }}>
                            {backtestResult.win_rate_pct}% ({backtestResult.winning_trades}W/{backtestResult.losing_trades}L)
                          </div>
                        </div>
                        <div style={{ background: '#0b0e14', padding: '6px 8px', borderRadius: 5, border: '1px solid #252b3b' }}>
                          <div style={{ fontSize: 10, color: '#8492a6' }}>Profit Factor</div>
                          <div className="mono" style={{ fontWeight: 700 }}>{backtestResult.profit_factor}</div>
                        </div>
                        <div style={{ background: '#0b0e14', padding: '6px 8px', borderRadius: 5, border: '1px solid #252b3b' }}>
                          <div style={{ fontSize: 10, color: '#8492a6' }}>Max Drawdown</div>
                          <div className="mono" style={{ fontWeight: 700, color: '#f6465d' }}>
                            -{backtestResult.max_drawdown_pct}%
                          </div>
                        </div>
                        <div style={{ background: '#0b0e14', padding: '6px 8px', borderRadius: 5, border: '1px solid #252b3b' }}>
                          <div style={{ fontSize: 10, color: '#8492a6' }}>Sharpe Ratio</div>
                          <div className="mono" style={{ fontWeight: 700 }}>{backtestResult.sharpe_ratio}</div>
                        </div>
                        <div style={{ background: '#0b0e14', padding: '6px 8px', borderRadius: 5, border: '1px solid #252b3b' }}>
                          <div style={{ fontSize: 10, color: '#8492a6' }}>Total Charges</div>
                          <div className="mono" style={{ fontWeight: 700, color: '#f59e0b' }}>
                            ₹{fmtINR(backtestResult.total_charges)}
                          </div>
                        </div>
                      </div>
                      <div style={{ flex: 1, minWidth: 0, border: '1px solid #252b3b', borderRadius: 5, overflow: 'hidden' }}>
                        <EquityCurveChart
                          data={backtestResult.equity_curve}
                          initialCapital={backtestResult.initial_capital}
                        />
                      </div>
                    </>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>

        {/* RIGHT: ORDER PAD & ALGO RUNNER */}
        <aside
          style={{
            width: 290,
            background: '#131722',
            borderLeft: '1px solid #252b3b',
            display: 'flex',
            flexDirection: 'column',
            flexShrink: 0,
          }}
        >
          <div style={{ display: 'flex', borderBottom: '1px solid #252b3b' }}>
            <button
              style={{
                flex: 1,
                padding: '10px 8px',
                background: rightTab === 'TRADE' ? '#1b202e' : 'transparent',
                border: 'none',
                borderBottom: rightTab === 'TRADE' ? '2px solid #2962ff' : '2px solid transparent',
                color: '#e2e8f0',
                fontWeight: 600,
                cursor: 'pointer',
              }}
              onClick={() => setRightTab('TRADE')}
            >
              Order Pad
            </button>
            <button
              style={{
                flex: 1,
                padding: '10px 8px',
                background: rightTab === 'ALGO' ? '#1b202e' : 'transparent',
                border: 'none',
                borderBottom: rightTab === 'ALGO' ? '2px solid #2962ff' : '2px solid transparent',
                color: '#e2e8f0',
                fontWeight: 600,
                cursor: 'pointer',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                gap: 5,
              }}
              onClick={() => setRightTab('ALGO')}
            >
              <Bot size={14} /> Algo Bot
            </button>
          </div>

          {rightTab === 'TRADE' ? (
            <form onSubmit={handleOrderSubmit} style={{ padding: 12, display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span style={{ fontWeight: 700, fontSize: 14 }}>{activeSymbol}</span>
                <span className="mono" style={{ fontSize: 11, color: '#8492a6' }}>
                  Bid {activeTick ? fmtINR(activeTick.bid) : '—'} / Ask {activeTick ? fmtINR(activeTick.ask) : '—'}
                </span>
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                <button
                  type="button"
                  className={`btn btn-buy ${side === 'BUY' ? 'active' : ''}`}
                  style={{ justifyContent: 'center', padding: 8 }}
                  onClick={() => setSide('BUY')}
                >
                  BUY
                </button>
                <button
                  type="button"
                  className={`btn btn-sell ${side === 'SELL' ? 'active' : ''}`}
                  style={{ justifyContent: 'center', padding: 8 }}
                  onClick={() => setSide('SELL')}
                >
                  SELL
                </button>
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                <div>
                  <label style={{ fontSize: 11, color: '#8492a6' }}>Order Type</label>
                  <select className="select" value={orderType} onChange={(e) => setOrderType(e.target.value as any)}>
                    <option value="MARKET">MARKET</option>
                    <option value="LIMIT">LIMIT</option>
                    <option value="SL-M">SL-M</option>
                  </select>
                </div>
                <div>
                  <label style={{ fontSize: 11, color: '#8492a6' }}>Product</label>
                  <select className="select" value={product} onChange={(e) => setProduct(e.target.value as any)}>
                    <option value="MIS">MIS (Intraday)</option>
                    <option value="CNC">CNC (Delivery)</option>
                    <option value="NRML">NRML (F&O)</option>
                  </select>
                </div>
              </div>

              <div>
                <label style={{ fontSize: 11, color: '#8492a6' }}>
                  Lots (1 lot = {activeInst?.lot_size ?? 1} qty • Total: {lots * (activeInst?.lot_size ?? 1)})
                </label>
                <input
                  type="number"
                  min={1}
                  className="input mono"
                  value={lots}
                  onChange={(e) => setLots(Math.max(1, Number(e.target.value)))}
                />
              </div>

              {orderType === 'LIMIT' && (
                <div>
                  <label style={{ fontSize: 11, color: '#8492a6' }}>Limit Price</label>
                  <input
                    type="number"
                    step="0.05"
                    className="input mono"
                    placeholder={activeTick ? String(activeTick.ltp) : ''}
                    value={limitPrice}
                    onChange={(e) => setLimitPrice(e.target.value)}
                    required
                  />
                </div>
              )}

              {orderType === 'SL-M' && (
                <div>
                  <label style={{ fontSize: 11, color: '#8492a6' }}>Trigger Price</label>
                  <input
                    type="number"
                    step="0.05"
                    className="input mono"
                    placeholder={activeTick ? String(activeTick.ltp) : ''}
                    value={triggerPrice}
                    onChange={(e) => setTriggerPrice(e.target.value)}
                    required
                  />
                </div>
              )}

              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                <div>
                  <label style={{ fontSize: 11, color: '#8492a6' }}>Stop Loss (Opt.)</label>
                  <input
                    type="number"
                    step="0.05"
                    className="input mono"
                    placeholder="Price"
                    value={stopLoss}
                    onChange={(e) => setStopLoss(e.target.value)}
                  />
                </div>
                <div>
                  <label style={{ fontSize: 11, color: '#8492a6' }}>Take Profit (Opt.)</label>
                  <input
                    type="number"
                    step="0.05"
                    className="input mono"
                    placeholder="Price"
                    value={takeProfit}
                    onChange={(e) => setTakeProfit(e.target.value)}
                  />
                </div>
              </div>

              <button
                type="submit"
                className={`btn ${side === 'BUY' ? 'btn-buy active' : 'btn-sell active'}`}
                style={{ justifyContent: 'center', padding: 10, marginTop: 4 }}
              >
                {side} {lots * (activeInst?.lot_size ?? 1)} {activeSymbol} ({orderType})
              </button>

              {orderFeedback && (
                <div
                  style={{
                    fontSize: 11,
                    padding: '6px 8px',
                    borderRadius: 5,
                    background: '#1b202e',
                    border: '1px solid #252b3b',
                  }}
                >
                  {orderFeedback}
                </div>
              )}
            </form>
          ) : (
            <div style={{ padding: 12, display: 'flex', flexDirection: 'column', gap: 10, flex: 1, minHeight: 0 }}>
              <div>
                <label style={{ fontSize: 11, color: '#8492a6' }}>Strategy</label>
                <select
                  className="select"
                  value={selectedAlgoId}
                  onChange={(e) => {
                    const id = e.target.value
                    setSelectedAlgoId(id)
                    const found = algos.find((a) => a.id === id)
                    if (found) setAlgoParams(found.params)
                  }}
                >
                  {algos.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.name}
                    </option>
                  ))}
                </select>
                <p style={{ fontSize: 11, color: '#8492a6', marginTop: 6, lineHeight: 1.4 }}>
                  {algos.find((a) => a.id === selectedAlgoId)?.description}
                </p>
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                {Object.entries(algoParams).map(([k, v]) => (
                  <div key={k}>
                    <label style={{ fontSize: 10, color: '#8492a6' }}>{k}</label>
                    <input
                      type="number"
                      step="0.05"
                      className="input mono"
                      value={v}
                      onChange={(e) =>
                        setAlgoParams((prev) => ({ ...prev, [k]: Number(e.target.value) }))
                      }
                    />
                  </div>
                ))}
              </div>

              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                {algoStatus.running ? (
                  <button
                    className="btn btn-sell active"
                    style={{ justifyContent: 'center', padding: 9 }}
                    onClick={handleStopAlgo}
                  >
                    Stop Algo ({algoStatus.symbol})
                  </button>
                ) : (
                  <button
                    className="btn btn-primary"
                    style={{ justifyContent: 'center', padding: 9 }}
                    onClick={handleStartAlgo}
                  >
                    Run Algo on {activeSymbol} ({timeframe})
                  </button>
                )}

                <button
                  className="btn"
                  style={{ justifyContent: 'center', padding: 8 }}
                  onClick={handleRunBacktest}
                  disabled={backtestLoading}
                >
                  <BarChart3 size={13} />
                  {backtestLoading ? 'Running Backtest...' : `Run Fast Backtest (${activeSymbol})`}
                </button>
              </div>

              <div style={{ fontSize: 11, fontWeight: 600, color: '#8492a6', marginTop: 4 }}>Algo Logs</div>
              <div
                className="mono"
                style={{
                  flex: 1,
                  background: '#0b0e14',
                  border: '1px solid #252b3b',
                  borderRadius: 5,
                  padding: 8,
                  fontSize: 11,
                  overflowY: 'auto',
                  lineHeight: 1.5,
                }}
              >
                {algoStatus.logs.length === 0 ? (
                  <span style={{ color: '#8492a6' }}>No algo logs yet.</span>
                ) : (
                  algoStatus.logs.map((l, idx) => <div key={idx}>{l}</div>)
                )}
              </div>
            </div>
          )}
        </aside>
      </div>
    </div>
  )
}
