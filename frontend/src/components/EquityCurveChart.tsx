import { useEffect, useRef } from 'react'
import { createChart, IChartApi, ISeriesApi, UTCTimestamp } from 'lightweight-charts'
import type { EquityPoint } from '../types'

interface EquityCurveChartProps {
  data: EquityPoint[]
  initialCapital: number
}

export function EquityCurveChart({ data, initialCapital }: EquityCurveChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const chartRef = useRef<IChartApi | null>(null)
  const seriesRef = useRef<ISeriesApi<'Area'> | null>(null)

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
      rightPriceScale: {
        borderColor: '#252b3b',
      },
      timeScale: {
        borderColor: '#252b3b',
        timeVisible: true,
        secondsVisible: false,
      },
    })

    const area = chart.addAreaSeries({
      lineColor: '#00c087',
      topColor: 'rgba(0, 192, 135, 0.35)',
      bottomColor: 'rgba(0, 192, 135, 0.02)',
      lineWidth: 2,
    })

    chartRef.current = chart
    seriesRef.current = area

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
    if (!seriesRef.current || !chartRef.current) return
    const lastEq = data.length > 0 ? data[data.length - 1].equity : initialCapital
    const isProfit = lastEq >= initialCapital
    seriesRef.current.applyOptions({
      lineColor: isProfit ? '#00c087' : '#f6465d',
      topColor: isProfit ? 'rgba(0, 192, 135, 0.32)' : 'rgba(246, 70, 93, 0.32)',
      bottomColor: isProfit ? 'rgba(0, 192, 135, 0.02)' : 'rgba(246, 70, 93, 0.02)',
    })
    seriesRef.current.setData(
      data.map((d) => ({
        time: d.time as UTCTimestamp,
        value: d.equity,
      })),
    )
    chartRef.current.timeScale().fitContent()
  }, [data, initialCapital])

  return <div ref={containerRef} style={{ width: '100%', height: '100%' }} />
}
