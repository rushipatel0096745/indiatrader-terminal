import { useEffect, useRef } from 'react'
import {
  createChart,
  IChartApi,
  ISeriesApi,
  SeriesMarker,
  Time,
  UTCTimestamp,
} from 'lightweight-charts'
import type { Candle, Trade } from '../types'

interface ChartPanelProps {
  symbol: string
  timeframe: string
  candles: Candle[]
  trades: Trade[]
}

function computeEma(candles: Candle[], period: number) {
  if (candles.length === 0) return []
  const alpha = 2 / (period + 1)
  let ema = candles[0].close
  return candles.map((c, idx) => {
    if (idx > 0) ema = alpha * c.close + (1 - alpha) * ema
    return { time: c.time as UTCTimestamp, value: Number(ema.toFixed(2)) }
  })
}

export function ChartPanel({ symbol, timeframe, candles, trades }: ChartPanelProps) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const chartRef = useRef<IChartApi | null>(null)
  const candleSeriesRef = useRef<ISeriesApi<'Candlestick'> | null>(null)
  const ema9Ref = useRef<ISeriesApi<'Line'> | null>(null)
  const ema21Ref = useRef<ISeriesApi<'Line'> | null>(null)

  useEffect(() => {
    if (!containerRef.current) return
    const chart = createChart(containerRef.current, {
      layout: {
        background: { color: '#0b0e14' },
        textColor: '#8492a6',
      },
      grid: {
        vertLines: { color: '#161b26' },
        horzLines: { color: '#161b26' },
      },
      crosshair: {
        mode: 0,
      },
      rightPriceScale: {
        borderColor: '#252b3b',
      },
      timeScale: {
        borderColor: '#252b3b',
        timeVisible: true,
        secondsVisible: false,
      },
    })

    const candleSeries = chart.addCandlestickSeries({
      upColor: '#00c087',
      downColor: '#f6465d',
      borderVisible: false,
      wickUpColor: '#00c087',
      wickDownColor: '#f6465d',
    })

    const ema9 = chart.addLineSeries({
      color: '#38bdf8',
      lineWidth: 1,
      priceLineVisible: false,
      lastValueVisible: false,
    })

    const ema21 = chart.addLineSeries({
      color: '#f59e0b',
      lineWidth: 1,
      priceLineVisible: false,
      lastValueVisible: false,
    })

    chartRef.current = chart
    candleSeriesRef.current = candleSeries
    ema9Ref.current = ema9
    ema21Ref.current = ema21

    const ro = new ResizeObserver((entries) => {
      if (!entries.length) return
      const { width, height } = entries[0].contentRect
      chart.applyOptions({ width, height })
    })
    ro.observe(containerRef.current)

    return () => {
      ro.disconnect()
      chart.remove()
    }
  }, [])

  useEffect(() => {
    if (!candleSeriesRef.current || !ema9Ref.current || !ema21Ref.current) return
    const formatted = candles.map((c) => ({
      time: c.time as UTCTimestamp,
      open: c.open,
      high: c.high,
      low: c.low,
      close: c.close,
    }))
    candleSeriesRef.current.setData(formatted)
    ema9Ref.current.setData(computeEma(candles, 9))
    ema21Ref.current.setData(computeEma(candles, 21))

    // Plot execution markers for this symbol
    const symTrades = trades
      .filter((t) => t.symbol === symbol && candles.length > 0)
      .slice(0, 50)
      .reverse()

    const markers: SeriesMarker<Time>[] = symTrades.map((t) => {
      // Snap trade timestamp to nearest candle time if needed
      let targetTime = t.chart_time
      if (candles.length > 0) {
        const lastTime = candles[candles.length - 1].time
        const firstTime = candles[0].time
        if (targetTime < firstTime) targetTime = firstTime
        if (targetTime > lastTime) targetTime = lastTime
        // Find closest candle bar
        let closest = candles[candles.length - 1].time
        let minDiff = Infinity
        for (const c of candles) {
          const diff = Math.abs(c.time - targetTime)
          if (diff < minDiff) {
            minDiff = diff
            closest = c.time
          }
        }
        targetTime = closest
      }

      return {
        time: targetTime as UTCTimestamp,
        position: t.side === 'BUY' ? 'belowBar' : 'aboveBar',
        color: t.side === 'BUY' ? '#00c087' : '#f6465d',
        shape: t.side === 'BUY' ? 'arrowUp' : 'arrowDown',
        text: `${t.side === 'BUY' ? 'B' : 'S'} ${t.quantity}@${t.price}`,
      }
    })

    // Markers must be sorted ascending by time
    markers.sort((a, b) => Number(a.time) - Number(b.time))
    candleSeriesRef.current.setMarkers(markers)
  }, [candles, trades, symbol])

  return (
    <div style={{ position: 'relative', width: '100%', height: '100%' }}>
      <div
        style={{
          position: 'absolute',
          top: 8,
          left: 12,
          zIndex: 10,
          display: 'flex',
          alignItems: 'center',
          gap: 12,
          pointerEvents: 'none',
          background: 'rgba(11, 14, 20, 0.72)',
          padding: '4px 10px',
          borderRadius: 6,
          border: '1px solid #252b3b',
        }}
      >
        <span style={{ fontWeight: 700, fontSize: 13 }}>{symbol}</span>
        <span style={{ color: '#8492a6', fontSize: 11 }}>{timeframe}</span>
        <span style={{ color: '#38bdf8', fontSize: 11 }}>EMA 9</span>
        <span style={{ color: '#f59e0b', fontSize: 11 }}>EMA 21</span>
      </div>
      <div ref={containerRef} style={{ width: '100%', height: '100%' }} />
    </div>
  )
}
