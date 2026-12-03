import { useEffect, useRef, useState } from 'react'
import { createChart, ColorType, type IChartApi, type ISeriesApi, type UTCTimestamp, type SeriesMarker } from 'lightweight-charts'
import { api } from '../services/api'

const INTERVALS = ['1m', '5m', '15m', '1h', '4h', '1d']

function ema(data: number[], period: number): (number | null)[] {
  const k = 2 / (period + 1); const out: (number | null)[] = []; let prev: number | null = null
  for (let i = 0; i < data.length; i++) {
    if (i < period - 1) { out.push(null); continue }
    if (prev === null) { prev = data.slice(0, period).reduce((a, b) => a + b, 0) / period; out.push(prev); continue }
    prev = data[i] * k + prev * (1 - k); out.push(prev)
  }
  return out
}
function rsi(data: number[], period = 14): (number | null)[] {
  const out: (number | null)[] = new Array(data.length).fill(null); if (data.length < period + 1) return out
  let ag = 0, al = 0
  for (let i = 1; i <= period; i++) { const d = data[i] - data[i - 1]; if (d > 0) ag += d; else al -= d }
  ag /= period; al /= period
  const val = () => al === 0 ? 100 : 100 - 100 / (1 + ag / al)
  out[period] = val()
  for (let i = period + 1; i < data.length; i++) {
    const d = data[i] - data[i - 1]; const g = d > 0 ? d : 0; const l = d < 0 ? -d : 0
    ag = (ag * (period - 1) + g) / period; al = (al * (period - 1) + l) / period; out[i] = val()
  }
  return out
}

export function CandleChart({ symbols, markers }: { symbols: string[]; markers: { time: number; side: string; symbol: string }[] }) {
  const [symbol, setSymbol] = useState(symbols[0] || 'BTCUSDT')
  const [interval, setIntervalV] = useState('1m')
  const [showEma, setShowEma] = useState(true)
  const [showRsi, setShowRsi] = useState(true)
  const [lastUpdate, setLastUpdate] = useState<number | null>(null)
  const chartRef = useRef<HTMLDivElement>(null)
  const chart = useRef<IChartApi | null>(null)
  const candleSeries = useRef<ISeriesApi<'Candlestick'> | null>(null)
  const volSeries = useRef<ISeriesApi<'Histogram'> | null>(null)
  const emaSeries = useRef<ISeriesApi<'Line'> | null>(null)
  const rsiSeries = useRef<ISeriesApi<'Line'> | null>(null)

  useEffect(() => {
    if (!chartRef.current) return
    const c = createChart(chartRef.current, {
      layout: { background: { type: ColorType.Solid, color: '#fff' }, textColor: '#475569', fontSize: 11 },
      grid: { vertLines: { color: '#f1f5f9' }, horzLines: { color: '#f1f5f9' } },
      rightPriceScale: { borderColor: '#e2e8f0' }, timeScale: { borderColor: '#e2e8f0', timeVisible: true, secondsVisible: false },
      autoSize: true, height: 380,
    })
    chart.current = c
    candleSeries.current = c.addCandlestickSeries({ upColor: '#10b981', downColor: '#ef4444', borderVisible: false, wickUpColor: '#10b981', wickDownColor: '#ef4444' })
    volSeries.current = c.addHistogramSeries({ priceFormat: { type: 'volume' }, priceScaleId: 'vol' })
    c.priceScale('vol').applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } })
    emaSeries.current = c.addLineSeries({ color: '#6366f1', lineWidth: 1, priceLineVisible: false, lastValueVisible: false })
    rsiSeries.current = c.addLineSeries({ color: '#f97316', lineWidth: 1, priceScaleId: 'rsi', priceLineVisible: false, lastValueVisible: false })
    c.priceScale('rsi').applyOptions({ scaleMargins: { top: 0.85, bottom: 0 }, borderVisible: false })
    return () => { c.remove(); chart.current = null }
  }, [])

  async function load() {
    try {
      const raw = await api.candles(symbol, interval, 200)
      const candles = raw.map((k: any) => ({ time: (k.open_time ?? k.time) as UTCTimestamp, open: +k.open, high: +k.high, low: +k.low, close: +k.close, volume: +k.volume }))
        .filter((k: any) => isFinite(k.open) && isFinite(k.close)).sort((a: any, b: any) => a.time - b.time)
      const times = candles.map((k: any) => k.time)
      candleSeries.current?.setData(candles.map((k: any) => ({ time: k.time, open: k.open, high: k.high, low: k.low, close: k.close })))
      volSeries.current?.setData(candles.map((k: any) => ({ time: k.time, value: k.volume, color: k.close >= k.open ? '#10b98155' : '#ef444455' })))
      const closes = candles.map((k: any) => k.close)
      const emaLine = ema(closes, 21)
      emaSeries.current?.setData(emaLine.map((v, i) => v == null ? null : { time: times[i], value: v }).filter(Boolean) as any)
      const rsiLine = rsi(closes, 14)
      rsiSeries.current?.setData(rsiLine.map((v, i) => v == null ? null : { time: times[i], value: v }).filter(Boolean) as any)
      // simulated buy/sell markers for THIS symbol
      const symMarks = markers.filter(m => m.symbol === symbol).map(m => ({
        time: Math.floor(m.time) as UTCTimestamp, position: m.side === 'buy' ? 'belowBar' : 'aboveBar',
        color: m.side === 'buy' ? '#10b981' : '#ef4444', shape: m.side === 'buy' ? 'arrowUp' : 'arrowDown',
        text: m.side === 'buy' ? 'COMPRA (sim)' : 'VENTA (sim)',
      })) as SeriesMarker<UTCTimestamp>[]
      symMarks.sort((a, b) => (a.time as number) - (b.time as number))
      candleSeries.current?.setMarkers(symMarks)
      setLastUpdate(Date.now())
    } catch { /* keep previous */ }
  }

  useEffect(() => { load() }, [symbol, interval])
  useEffect(() => { load() }, [markers.length])
  useEffect(() => { const t = setInterval(load, 15000); return () => clearInterval(t) }, [symbol, interval, markers.length])
  useEffect(() => { emaSeries.current?.applyOptions({ visible: showEma }) }, [showEma])
  useEffect(() => { rsiSeries.current?.applyOptions({ visible: showRsi }) }, [showRsi])

  return (
    <div className="card p-3">
      <div className="flex flex-wrap items-center gap-2 mb-2">
        <h2 className="text-sm font-semibold mr-1">Gráfico</h2>
        <select value={symbol} onChange={e => setSymbol(e.target.value)} className="text-xs border border-slate-200 rounded-md px-2 py-1 bg-white">
          {symbols.map(s => <option key={s} value={s}>{s}</option>)}
        </select>
        <select value={interval} onChange={e => setIntervalV(e.target.value)} className="text-xs border border-slate-200 rounded-md px-2 py-1 bg-white">
          {INTERVALS.map(i => <option key={i} value={i}>{i}</option>)}
        </select>
        <label className="text-xs flex items-center gap-1"><input type="checkbox" checked={showEma} onChange={e => setShowEma(e.target.checked)} /> EMA21</label>
        <label className="text-xs flex items-center gap-1"><input type="checkbox" checked={showRsi} onChange={e => setShowRsi(e.target.checked)} /> RSI14</label>
        <span className="text-[10px] text-slate-400 ml-auto mono">OHLCV real · {lastUpdate ? new Date(lastUpdate).toLocaleTimeString() : '—'}</span>
      </div>
      <div ref={chartRef} className="w-full" style={{ height: 380 }} />
      <div className="text-[10px] text-slate-400 mt-1">Velas + volumen reales. Marcadores = operaciones simuladas. EMA21 + RSI14 calculados en cliente.</div>
    </div>
  )
}
