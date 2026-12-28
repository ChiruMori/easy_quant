import { LineChart } from "echarts/charts"
import { DataZoomComponent, GridComponent } from "echarts/components"
import { init, use as register } from "echarts/core"
import { CanvasRenderer } from "echarts/renderers"
import { useEffect, useRef } from "react"

register([LineChart, GridComponent, DataZoomComponent, CanvasRenderer])

export default function PortfolioZoom({
  days,
  data,
  start,
  end,
  onRange,
}: {
  days: string[]
  data: Record<string, unknown>[]
  start: number
  end: number
  onRange: (start: number, end: number) => void
}) {
  const host = useRef<HTMLDivElement>(null)
  const selection = useRef({ start, end, onRange })
  useEffect(() => {
    selection.current = { start, end, onRange }
  }, [start, end, onRange])
  useEffect(() => {
    const node = host.current
    if (!node) return
    const chart = init(node)
    const last = days.length - 1
    const { start, end } = selection.current
    chart.setOption({
      animation: false,
      grid: { show: false, height: 1, top: -10 },
      xAxis: { type: "category", show: false, data: days },
      yAxis: { type: "value", scale: true, show: false },
      series: [{ type: "line", showSymbol: false, data: data.map((row) => row.line0) }],
      dataZoom: [
        {
          type: "slider",
          showDataShadow: true,
          left: 14,
          right: 14,
          height: 30,
          top: 14,
          start: (start * 100) / last,
          end: (end * 100) / last,
          minValueSpan: 1,
          textStyle: { color: getComputedStyle(node).color },
        },
      ],
    })
    chart.on("datazoom", (event) => {
      if (!event || typeof event !== "object" || !("start" in event && "end" in event)) return
      const first = Math.round((Number(event.start) * last) / 100)
      const final = Math.round((Number(event.end) * last) / 100)
      if (first >= 0 && final <= last && first <= final) selection.current.onRange(first, final)
    })
    const observer = new ResizeObserver(() => chart.resize())
    observer.observe(node)
    return () => {
      observer.disconnect()
      chart.dispose()
    }
  }, [days, data])
  return (
    <div className="min-w-0 text-muted-foreground">
      <div ref={host} className="h-14 w-full" aria-label="拖动两端选择范围，拖动中间移动窗口" />
      <div className="text-center text-xs tabular-nums">
        {days[start]} 至 {days[end]}
      </div>
    </div>
  )
}
