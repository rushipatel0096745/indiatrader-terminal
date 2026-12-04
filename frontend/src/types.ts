export interface Instrument {
  symbol: string
  name: string
  exchange: string
  asset_class: 'INDEX' | 'EQUITY' | 'FUTURES' | 'OPTIONS'
  currency: string
  timezone: string
  tick_size: number
  lot_size: number
  base_price: number
  tradable: boolean
}

export interface Tick {
  symbol: string
  timestamp: number
  ltp: number
  bid: number
  ask: number
  volume: number
  change: number
  change_pct: number
}

export interface Candle {
  time: number
  open: number
  high: number
  low: number
  close: number
  volume: number
}

export interface ChargesBreakdown {
  brokerage: number
  stt: number
  exchange_txn: number
  sebi_fee: number
  stamp_duty: number
  gst: number
  total: number
}

export interface Order {
  order_id: string
  symbol: string
  side: 'BUY' | 'SELL'
  order_type: 'MARKET' | 'LIMIT' | 'SL' | 'SL-M'
  product: 'MIS' | 'CNC' | 'NRML'
  quantity: number
  price?: number | null
  trigger_price?: number | null
  stop_loss?: number | null
  take_profit?: number | null
  filled_price?: number | null
  status: 'OPEN' | 'FILLED' | 'CANCELLED' | 'REJECTED'
  status_message: string
  tag: string
  charges: ChargesBreakdown
  created_at: string
  filled_at?: string | null
}

export interface Trade {
  trade_id: string
  order_id: string
  symbol: string
  side: 'BUY' | 'SELL'
  product: 'MIS' | 'CNC' | 'NRML'
  quantity: number
  price: number
  charges: ChargesBreakdown
  realized_pnl: number
  tag: string
  timestamp: string
  chart_time: number
}

export interface Position {
  symbol: string
  product: 'MIS' | 'CNC' | 'NRML'
  quantity: number
  avg_price: number
  ltp: number
  unrealized_pnl: number
  realized_pnl: number
  margin_used: number
  stop_loss?: number | null
  take_profit?: number | null
}

export interface AccountSummary {
  initial_capital: number
  cash_balance: number
  used_margin: number
  free_margin: number
  realized_pnl: number
  unrealized_pnl: number
  total_charges: number
  equity: number
  slippage_bps: number
}

export interface AlgoInfo {
  id: string
  name: string
  description: string
  params: Record<string, number>
}

export interface AlgoStatus {
  running: boolean
  algo_id?: string | null
  symbol?: string | null
  timeframe: string
  params: Record<string, number>
  logs: string[]
}

export interface EquityPoint {
  time: number
  equity: number
  drawdown_pct: number
}

export interface BacktestResult {
  algo_id: string
  symbol: string
  timeframe: string
  params: Record<string, number>
  candles_tested: number
  initial_capital: number
  final_equity: number
  net_pnl: number
  gross_pnl: number
  total_charges: number
  return_pct: number
  total_trades: number
  winning_trades: number
  losing_trades: number
  win_rate_pct: number
  profit_factor: number
  max_drawdown: number
  max_drawdown_pct: number
  sharpe_ratio: number
  equity_curve: EquityPoint[]
  trades: Trade[]
  logs: string[]
}
