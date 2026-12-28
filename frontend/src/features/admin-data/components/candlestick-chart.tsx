import type { EChartsOption } from "echarts"
import { BarChart, CandlestickChart as EChartsCandlestickChart, LineChart } from "echarts/charts"
import {
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  MarkPointComponent,
  TooltipComponent,
} from "echarts/components"
import { init, use as registerModules } from "echarts/core"
import { CanvasRenderer } from "echarts/renderers"
import { useEffect, useRef } from "react"

import { bands, type CandleBar, type CandlePeriod, indicators, movingAverage } from "../candles"

registerModules([
  EChartsCandlestickChart,
  LineChart,
  BarChart,
  LegendComponent,
  MarkPointComponent,
  DataZoomComponent,
  GridComponent,
  TooltipComponent,
  CanvasRenderer,
])

const formatPrice = (value: number) => String(Number(value.toFixed(3)))
export const formatVolume = (value: number) => Number((value / 1e8).toFixed(5)) + "亿"
export function formatCandleTooltip(
  bar: CandleBar,
  average?: number | null,
  label = "MA5（5日）",
): string {
  const day = bar.trading_day.replace(/[^0-9-]/g, "")
  return [
    `日期：${day}`,
    `开盘：${formatPrice(Number(bar.open))}`,
    `收盘：${formatPrice(Number(bar.close))}`,
    `最低：${formatPrice(Number(bar.low))}`,
    `最高：${formatPrice(Number(bar.high))}`,
    ...(average === null || average === undefined ? [] : [`${label}：${average.toFixed(2)}`]),
  ].join("<br/>")
}

export function candlestickOption(
  bars: CandleBar[],
  upColor: string,
  downColor: string,
  period: CandlePeriod = "day",
): EChartsOption {
  const { expma, sar } = indicators(bars)
  const { bbi, middle, upper, lower } = bands(bars)
  const average = movingAverage(bars)
  const label = `MA5（5${period === "day" ? "日" : period === "week" ? "周" : "月"}）`
  return {
    animation: false,
    grid: [
      { left: 74, right: 16, top: 84, height: "44%" },
      { left: 74, right: 16, top: "68%", height: "15%" },
    ],
    axisPointer: { link: [{ xAxisIndex: "all" }] },
    legend: {
      data: ["K 线", label, "EXPMA12", "SAR", "BOLL", "BBI", "成交量"],
      selected: { BOLL: false, BBI: false, EXPMA12: false, SAR: false },
      top: 0,
    },
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "cross" },
      formatter: (params: unknown) => {
        const item = Array.isArray(params) ? params[0] : params
        const index =
          item && typeof item === "object" && "dataIndex" in item ? Number(item.dataIndex) : -1
        const bar = bars[index]
        return bar
          ? formatCandleTooltip(bar, average[index], label) +
              "<br/>成交量：" +
              formatVolume(Number(bar.volume ?? 0))
          : ""
      },
    },
    xAxis: [0, 1].map((gridIndex) => ({
      type: "category" as const,
      gridIndex,
      data: bars.map((bar) => bar.trading_day),
      axisLabel: { show: gridIndex === 1 },
    })),
    yAxis: [
      {
        type: "value",
        scale: true,
        axisLabel: { formatter: formatPrice },
        axisPointer: { label: { formatter: ({ value }) => formatPrice(Number(value)) } },
      },
      {
        type: "value",
        gridIndex: 1,
        splitNumber: 2,
        axisPointer: { label: { formatter: ({ value }) => formatVolume(Number(value)) } },
        axisLabel: {
          formatter: formatVolume,
        },
      },
    ],
    dataZoom: [
      {
        type: "inside",
        xAxisIndex: [0, 1],
        start: Math.max(0, (1 - 80 / bars.length) * 100),
        end: 100,
        zoomOnMouseWheel: true,
        moveOnMouseMove: true,
      },
      {
        type: "slider",
        xAxisIndex: [0, 1],
        start: Math.max(0, (1 - 80 / bars.length) * 100),
        end: 100,
        bottom: 24,
      },
    ],
    series: [
      {
        name: "K 线",
        type: "candlestick",
        markPoint: {
          symbol: "circle",
          symbolSize: 5,
          label: {
            show: true,
            formatter: (p) => formatPrice(Number(p.value)),
            color: "inherit",
            backgroundColor: "rgba(128,128,128,0.12)",
            padding: 3,
          },
          data: [
            {
              name: "最高",
              type: "max",
              valueDim: "highest",
              label: { position: "top" },
              itemStyle: { color: upColor },
            },
            {
              name: "最低",
              type: "min",
              valueDim: "lowest",
              label: { position: "bottom" },
              itemStyle: { color: downColor },
            },
          ],
        },
        data: bars.map((bar) => [bar.open, bar.close, bar.low, bar.high].map(Number)),
        itemStyle: {
          color: upColor,
          color0: downColor,
          borderColor: upColor,
          borderColor0: downColor,
        },
      },
      {
        name: label,
        type: "line",
        data: average,
        showSymbol: false,
        connectNulls: false,
        lineStyle: { width: 1.5 },
        itemStyle: { color: "#f59e0b" },
      },
      { type: "line", name: "BBI", data: bbi, showSymbol: false },
      ...[upper, middle, lower].map((data, i) => ({
        type: "line" as const,
        name: "BOLL",
        showSymbol: false,
        data,
        lineStyle: { width: 1.3, color: i === 1 ? "#eab308" : "#818cf8" },
      })),
      { type: "line", name: "EXPMA12", showSymbol: false, data: expma },
      { type: "line", name: "SAR", symbolSize: 4, lineStyle: { opacity: 0 }, data: sar },
      {
        type: "bar",
        name: "成交量",
        xAxisIndex: 1,
        yAxisIndex: 1,
        data: bars.map((b) => ({
          value: Number(b.volume ?? 0),
          itemStyle: { color: Number(b.close) >= Number(b.open) ? upColor : downColor },
        })),
      },
    ],
  }
}

export function CandlestickChart({
  bars,
  period = "day",
}: {
  bars: CandleBar[]
  period?: CandlePeriod
}) {
  const element = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!element.current) return
    const style = getComputedStyle(document.documentElement)
    const upColor = style.getPropertyValue("--market-up").trim() || "#d92d36"
    const downColor = style.getPropertyValue("--market-down").trim() || "#15935b"
    const chart = init(element.current)
    chart.setOption(candlestickOption(bars, upColor, downColor, period))
    const observer = new ResizeObserver(() => chart.resize())
    observer.observe(element.current)
    return () => {
      observer.disconnect()
      chart.dispose()
    }
  }, [bars, period])

  return (
    <div ref={element} role="img" aria-label="可缩放和拖动的 K 线图" className="h-[520px] w-full" />
  )
}
