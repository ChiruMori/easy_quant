import { init, use } from "echarts/core"
import { SVGRenderer } from "echarts/renderers"
import { describe, expect, it, vi } from "vitest"

import { candlestickOption, formatCandleTooltip, formatVolume } from "./candlestick-chart"

describe("A 股 K 线配置", () => {
  it("复权价最多三位小数，成交量使用亿", () => {
    expect(
      formatCandleTooltip({
        trading_day: "2026-10-09",
        open: "12.12356789012",
        close: "13",
        high: "14",
        low: "11",
      }),
    ).toContain("开盘：12.124")
    expect(formatVolume(125000000)).toBe("1.25亿")
  })

  it("MA5 从所选区间第五个交易日起绘制，使用历史五日收盘且不泄漏后续值", () => {
    const bars = ["0.1", "0.2", "0.3", "0.4", "0.5", "100"].map((close, index) => ({
      trading_day: `2026-09-${21 + index}`,
      open: close,
      close,
      low: close,
      high: close,
    }))
    const option = candlestickOption(bars, "red", "green")
    const series = option.series as Array<{
      type: string
      name: string
      data: Array<number | null>
      connectNulls: boolean
    }>
    expect(series[1].data).toEqual([null, null, null, null, 0.3, 20.28])
    expect(series[1].name).toBe("MA5（5日）")
    expect(series[1].connectNulls).toBe(false)
    const formatter = (option.tooltip as { formatter: (params: unknown) => string }).formatter
    expect(formatter([{ dataIndex: 3 }])).not.toContain("MA5")
    expect(formatter([{ dataIndex: 4 }])).toContain("MA5（5日）：0.30")
    const shorter = candlestickOption(bars.slice(0, 4), "red", "green").series as typeof series
    expect(shorter[1].data).toEqual([null, null, null, null])
    const weekly = candlestickOption(bars, "red", "green", "week").series as typeof series
    expect(weekly[1].name).toBe("MA5（5周）")
  })
  it("使用红涨绿跌 OHLC 和可拖动、缩放的数据窗口", () => {
    const option = candlestickOption(
      [{ trading_day: "2026-09-29", open: "10", close: "11", low: "9", high: "12" }],
      "#d92d36",
      "#15935b",
    )
    const series = JSON.stringify(option.series)
    const zoom = JSON.stringify(option.dataZoom)
    expect(series).toContain('"type":"bar"')
    expect(series).toContain("SAR")
    expect(series).toContain("EXPMA12")
    expect(zoom).toContain('"xAxisIndex":[0,1]')
    expect(series).toContain('"type":"candlestick"')
    expect(series).toContain('"data":[[10,11,9,12]]')
    expect(series).toContain('"color":"#d92d36"')
    expect(series).toContain('"color0":"#15935b"')
    expect(zoom).toContain('"type":"inside"')
    expect(zoom).toContain('"moveOnMouseMove":true')
    expect(zoom).toContain('"type":"slider"')
  })

  it("数据提示使用中文字段名称", () => {
    const bar = { trading_day: "2026-09-29", open: "10", close: "11", low: "9", high: "12" }
    expect(formatCandleTooltip(bar)).toBe(
      "日期：2026-09-29<br/>开盘：10<br/>收盘：11<br/>最低：9<br/>最高：12",
    )
    const option = candlestickOption([bar], "#d92d36", "#15935b")
    const tooltip = option.tooltip as { formatter: (params: unknown) => string }
    expect(tooltip.formatter([{ dataIndex: 0 }])).toContain("开盘：10")
    expect(JSON.stringify(option.series)).toContain('"name":"K 线"')
  })
})

it("可见窗口变化时重新取最高价与最低价", () => {
  const context = vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null)
  use([SVGRenderer])
  const chart = init(null, undefined, { renderer: "svg", ssr: true, width: 850, height: 520 })
  try {
    const bars = Array.from({ length: 6 }, (_, i) => ({
      trading_day: `2026-11-0${i + 1}`,
      open: "10",
      close: "10",
      high: i === 0 ? "22.37" : "14.53",
      low: i === 0 ? "3.16" : "8.29",
    }))
    chart.setOption(candlestickOption(bars, "red", "green"))
    chart.dispatchAction({ type: "dataZoom", start: 0, end: 100 })
    expect(chart.renderToSVGString()).toContain(">22.37<")
    expect(chart.renderToSVGString()).toContain(">3.16<")
    chart.dispatchAction({ type: "dataZoom", start: 45, end: 100 })
    const zoomed = chart.renderToSVGString()
    expect(zoomed).toContain(">14.53<")
    expect(zoomed).toContain(">8.29<")
    expect(zoomed).not.toContain(">22.37<")
  } finally {
    chart.dispose()
    context.mockRestore()
  }
})
