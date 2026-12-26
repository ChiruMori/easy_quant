import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, render, screen } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { listIndices } from "./api"
import { IndicesPanel } from "./pages/indices-page"

vi.mock("./api", () => ({ listIndices: vi.fn() }))
const data = {
  recommended_end_day: "2026-09-29",
  calendar_estimated: false,
  items: [
    {
      symbol: "sh000300",
      name: "沪深300",
      exchange: "上海证券交易所",
      tradable: false as const,
      adjustment: "none" as const,
      first_trading_day: null,
      last_trading_day: null,
      record_count: 0,
      sync_status: "未同步",
    },
  ],
}
const renderPage = () =>
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <MemoryRouter>
        <IndicesPanel />
      </MemoryRouter>
    </QueryClientProvider>,
  )
afterEach(cleanup)
beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(listIndices).mockResolvedValue(data)
})

describe("指数数据", () => {
  it("指数由计划任务更新，名称直接进入详情", async () => {
    renderPage()
    expect(await screen.findByRole("link", { name: /沪深300/ })).toHaveAttribute(
      "href",
      "/admin/data/instruments/sh000300",
    )
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument()
    expect(screen.queryByRole("button")).not.toBeInTheDocument()
  })
})
