import Decimal from "decimal.js"

import type { DailyBar } from "./types"

export type CandlePeriod = "day" | "week" | "month"
export type CandleBar = Pick<DailyBar, "trading_day" | "open" | "high" | "low" | "close"> & {
  volume?: string
}

export function movingAverage(bars: CandleBar[], window = 5): Array<number | null> {
  let sum = new Decimal(0)
  return bars.map((bar, index) => {
    sum = sum.plus(bar.close)
    if (index >= window) sum = sum.minus(bars[index - window].close)
    return index + 1 < window ? null : sum.div(window).toNumber()
  })
}

function periodKey(day: string, period: CandlePeriod): string {
  if (period === "day") return day
  if (period === "month") return day.slice(0, 7)
  const date = new Date(`${day}T00:00:00Z`)
  date.setUTCDate(date.getUTCDate() - ((date.getUTCDay() + 6) % 7))
  return date.toISOString().slice(0, 10)
}

export function aggregateCandles(bars: DailyBar[], period: CandlePeriod): CandleBar[] {
  const result: CandleBar[] = []
  let currentKey = ""
  for (const bar of [...bars].sort((left, right) =>
    left.trading_day.localeCompare(right.trading_day),
  )) {
    const key = periodKey(bar.trading_day, period)
    const last = result.at(-1)
    if (key !== currentKey || !last) {
      result.push({
        trading_day: bar.trading_day,
        open: bar.open,
        high: bar.high,
        low: bar.low,
        close: bar.close,
        volume: bar.volume,
      })
      currentKey = key
      continue
    }
    last.trading_day = bar.trading_day
    last.high = Decimal.max(last.high, bar.high).toString()
    last.low = Decimal.min(last.low, bar.low).toString()
    last.close = bar.close
    last.volume = new Decimal(last.volume ?? 0).plus(bar.volume ?? 0).toString()
  }
  return result
}

export function indicators(bars: CandleBar[]) {
  let ema = Number(bars[0]?.close),
    rising = true,
    extreme = Number(bars[0]?.high),
    stop = Number(bars[0]?.low),
    step = 0.02
  const expma = bars.map((bar) => (ema += ((Number(bar.close) - ema) * 2) / 13))
  const sar = bars.map((bar, i) => {
    if (!i) return null
    const high = Number(bar.high),
      low = Number(bar.low)
    const prev = bars.slice(Math.max(0, i - 2), i)
    const next = stop + step * (extreme - stop)
    stop = rising
      ? Math.min(next, ...prev.map((p) => Number(p.low)))
      : Math.max(next, ...prev.map((p) => Number(p.high)))
    if (rising ? low < stop : high > stop) {
      rising = !rising
      stop = rising ? Math.min(low, extreme) : Math.max(high, extreme)
      extreme = rising ? high : low
      step = 0.02
    } else if (rising ? high > extreme : low < extreme) {
      extreme = rising ? high : low
      step = Math.min(0.2, step + 0.02)
    }
    return stop
  })
  return { expma, sar }
}

export function bands(bars: CandleBar[]) {
  const averages = [3, 6, 12, 24].map((n) => movingAverage(bars, n))
  const bbi = bars.map((_, i) =>
    i < 23 ? null : averages.reduce((s, a) => s + Number(a[i]), 0) / 4,
  )
  const middle = movingAverage(bars, 20)
  const width = middle.map((m, i) =>
    m === null
      ? 0
      : 2 *
        Math.sqrt(
          bars.slice(i - 19, i + 1).reduce((s, b) => s + (Number(b.close) - m) ** 2, 0) / 20,
        ),
  )
  return {
    bbi,
    middle,
    upper: middle.map((m, i) => (m === null ? null : m + width[i])),
    lower: middle.map((m, i) => (m === null ? null : m - width[i])),
  }
}
