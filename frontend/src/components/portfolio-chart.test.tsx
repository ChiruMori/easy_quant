import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"

import { apiRequest } from "@/lib/api/client"

import { CollapsedDescription } from "./collapsed-description"
import { groupTradeMarkers, PortfolioChart, trailingStart } from "./portfolio-chart"

vi.mock("@/lib/api/client", () => ({ apiRequest: vi.fn() }))
afterEach(() => {
  cleanup()
  vi.resetAllMocks()
})
const series = [
  {
    id: "main",
    name: "组合",
    points: [
      { day: "2026-10-21", amount: "1000", return_rate: "0" },
      { day: "2026-10-22", amount: "1100", return_rate: "0.1" },
    ],
  },
]

it("同日买卖分组且保留多笔明细；不把无估值日和非成交动作画成买卖点", () => {
  const trade = {
    day: "2026-10-21",
    action: "buy",
    symbol: "000001",
    quantity: "100",
    price: "10.125",
  }
  const groups = groupTradeMarkers(
    [
      trade,
      { ...trade, symbol: "000002" },
      { ...trade, action: "sell" },
      { ...trade, action: "hold" },
      { ...trade, day: "2026-10-23" },
    ],
    [...series[0].points, { day: "2026-10-23", amount: null, return_rate: null }],
  )
  expect(groups.map((group) => [group.action, group.trades.length])).toEqual([["mixed", 3]])
})

it("切换单位、临时添加移除与失败后重试；实盘无回测来源", async () => {
  vi.mocked(apiRequest)
    .mockResolvedValueOnce([{ id: "sh000300", name: "沪深300" }])
    .mockRejectedValueOnce(new Error("缺少行情"))
    .mockResolvedValueOnce({ id: "instrument:sh000300", name: "沪深300", points: series[0].points })
  render(<PortfolioChart kind="live" resourceId="l" series={series} amountLabel="累计收益" />)
  fireEvent.mouseDown(screen.getByRole("tab", { name: "收益率（%）" }), {
    button: 0,
    ctrlKey: false,
  })
  expect(screen.getByRole("img")).toHaveAccessibleName(/单位为%/)
  fireEvent.click(screen.getByRole("button", { name: "添加对比" }))
  expect(screen.queryByRole("combobox", { name: "对比来源" })).not.toBeInTheDocument()
  fireEvent.change(screen.getByLabelText("搜索对比对象"), { target: { value: "沪深300" } })
  fireEvent.click(screen.getByRole("button", { name: "搜索" }))
  fireEvent.click(await screen.findByRole("button", { name: "沪深300 · sh000300" }))
  await screen.findByText("缺少行情")
  fireEvent.click(screen.getByRole("button", { name: "沪深300 · sh000300" }))
  const remove = await screen.findByRole("button", { name: "移除对比 沪深300" })
  expect(apiRequest).toHaveBeenLastCalledWith("/chart-comparisons/live/l/series?symbol=sh000300")
  fireEvent.click(remove)
  await waitFor(() =>
    expect(screen.queryByRole("button", { name: "移除对比 沪深300" })).not.toBeInTheDocument(),
  )
})

it("长说明只显示15字，悬停和点击显示全文", async () => {
  const text = "这是超过十五个字的完整操作建议说明内容，用于核对。"
  render(<CollapsedDescription text={text} />)
  const trigger = screen.getByRole("button", { name: /^查看完整说明/ })
  expect(trigger).toHaveTextContent(Array.from(text).slice(0, 15).join("") + "…")
  fireEvent.mouseEnter(trigger)
  expect(await screen.findByText(text)).toBeInTheDocument()
  fireEvent.click(trigger)
  expect(screen.getByText(text)).toBeInTheDocument()
})

it("三个月窗口按自然月回退并处理月末", () => {
  expect(trailingStart(["2024-02-28", "2024-02-29", "2024-05-31"], 3)).toBe(1)
})
