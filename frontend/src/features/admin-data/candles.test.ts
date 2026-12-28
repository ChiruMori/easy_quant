import { describe, expect, it } from "vitest"

import { aggregateCandles, bands, indicators } from "./candles"
import type { DailyBar } from "./types"

const bars: DailyBar[] = [
  {
    symbol: "000001",
    trading_day: "2025-12-31",
    open: "10.10",
    high: "10.50",
    low: "9.90",
    close: "10.20",
    volume: "1",
  },
  {
    symbol: "000001",
    trading_day: "2026-01-02",
    open: "10.20",
    high: "11.10",
    low: "10.00",
    close: "10.90",
    volume: "1",
  },
  {
    symbol: "000001",
    trading_day: "2026-01-05",
    open: "10.90",
    high: "11.00",
    low: "10.30",
    close: "10.50",
    volume: "1",
  },
]

describe("A 股 K 线周期", () => {
  it("EXPMA 与 SAR 只依赖当期及历史", () => {
    const daily = aggregateCandles(bars, "day")
    const { expma, sar } = indicators(daily)
    expect(expma[1]).toBeCloseTo(10.2 + ((10.9 - 10.2) * 2) / 13)
    expect(sar.slice(0, 2)).toEqual([null, 9.9])
    expect(indicators(daily.slice(0, 2))).toEqual({
      expma: expma.slice(0, 2),
      sar: sar.slice(0, 2),
    })
  })

  it("日线按交易日排序且不修改原始数据", () => {
    const reversed = [...bars].reverse()
    expect(aggregateCandles(reversed, "day").map((bar) => bar.trading_day)).toEqual([
      "2025-12-31",
      "2026-01-02",
      "2026-01-05",
    ])
    expect(reversed[0].trading_day).toBe("2026-01-05")
  })

  it("周线跨年按同一自然周聚合，月线按月聚合", () => {
    expect(aggregateCandles(bars, "week")).toEqual([
      {
        trading_day: "2026-01-02",
        open: "10.10",
        high: "11.1",
        low: "9.9",
        close: "10.90",
        volume: "2",
      },
      {
        trading_day: "2026-01-05",
        open: "10.90",
        high: "11.00",
        low: "10.30",
        close: "10.50",
        volume: "1",
      },
    ])
    expect(aggregateCandles(bars, "month")).toHaveLength(2)
    expect(aggregateCandles(bars, "month")[1]).toEqual({
      trading_day: "2026-01-05",
      open: "10.20",
      high: "11.1",
      low: "10",
      close: "10.50",
      volume: "2",
    })
  })
})

it("BOLL 使用20期总体标准差，BBI 等待24期", () => {
  const data = bands(Array.from({ length: 24 }, (_, i) => ({ ...bars[0], close: String(i + 1) })))
  expect(data.upper[18]).toBeNull()
  expect(data.upper[19]).toBeCloseTo(10.5 + 2 * Math.sqrt(33.25))
  expect(data.lower[19]).toBeCloseTo(10.5 - 2 * Math.sqrt(33.25))
  expect(data.bbi[22]).toBeNull()
  expect(data.bbi[23]).toBe((23 + 21.5 + 18.5 + 12.5) / 4)
})
