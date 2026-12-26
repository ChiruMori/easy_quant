import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"

import { listJobs } from "./api"
import { JobsPage } from "./pages/jobs-page"

vi.mock("./api", () => ({ listJobs: vi.fn() }))
afterEach(() => {
  cleanup()
  vi.resetAllMocks()
})

const renderPage = () =>
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <JobsPage />
    </QueryClientProvider>,
  )

it("后台任务向服务端翻页、跳页并展示总数", async () => {
  vi.mocked(listJobs).mockImplementation(async (page = 1) => ({
    items: [
      {
        id: `job-${page}`,
        job_type: `任务第${page}页`,
        status: "succeeded",
        available_at: "2026-09-29T08:00:00Z",
        attempt_count: 1,
      },
    ],
    total: 45,
    page,
    page_size: 20,
  }))
  renderPage()
  await screen.findByText("任务第1页")
  expect(screen.getByRole("button", { name: "上一页" })).toBeDisabled()
  fireEvent.click(screen.getByRole("button", { name: "下一页" }))
  await screen.findByText("任务第2页")
  expect(listJobs).toHaveBeenLastCalledWith(2)
  fireEvent.change(screen.getByRole("spinbutton", { name: "跳转页码" }), { target: { value: "3" } })
  fireEvent.click(screen.getByRole("button", { name: /^跳转$/ }))
  await screen.findByText("任务第3页")
  expect(screen.getByRole("button", { name: "下一页" })).toBeDisabled()
  expect(screen.getByText(/共 45 个任务 · 第 3 \/ 3 页/)).toBeInTheDocument()
})

it("加载失败显示错误并可重试，空列表不显示分页", async () => {
  vi.mocked(listJobs)
    .mockRejectedValueOnce(new Error("任务不可用"))
    .mockResolvedValue({ items: [], total: 0, page: 1, page_size: 20 })
  renderPage()
  await screen.findByText("任务不可用")
  fireEvent.click(screen.getByRole("button", { name: "重试" }))
  await screen.findByText("暂无后台任务")
  expect(screen.queryByRole("navigation", { name: "后台任务分页" })).not.toBeInTheDocument()
})

it("权益任务区分网络重试、窗口外证据缺口与旧任务的最终失败", async () => {
  const job = {
    job_type: "tdx-equity-enrichment",
    available_at: "2026-09-29T08:00:00Z",
    attempt_count: 2,
  }
  vi.mocked(listJobs).mockResolvedValue({
    items: [
      {
        ...job,
        id: "waiting",
        status: "queued",
        result_summary: {
          total: 2,
          completed: 1,
          deferred: 1,
          status: "running",
          retry_symbol: "000001",
          retry_reason: "巨潮权益资料域名解析失败",
          retry_number: 1,
          retry_limit: 3,
          retry_after_seconds: 15,
        },
      },
      {
        ...job,
        id: "finished",
        status: "succeeded",
        result_summary: {
          total: 2,
          completed: 2,
          recovered: 1,
          unresolved: 5,
          recent_unresolved: 0,
        },
      },
      {
        ...job,
        id: "legacy",
        status: "failed",
        result_summary: {
          total: 81,
          completed: 12,
          deferred: 69,
          unresolved: 4,
          failed: ["000002"],
          failed_reasons: { "000002": "巨潮权益资料域名解析失败" },
        },
        error_summary: { message: "部分证券权益资料请求失败" },
      },
    ],
    page: 1,
    page_size: 20,
    total: 3,
  })
  renderPage()
  expect(await screen.findByText(/000001 .*已安排第 1 \/ 3 次重试（间隔 15 秒）/)).toBeVisible()
  expect(screen.getByText(/待检查 1 只/)).toBeVisible()
  expect(screen.getByText(/重试恢复 1 只/)).toBeVisible()
  expect(screen.getByText(/近期 0 条，窗口外 5 条/)).toBeVisible()
  expect(screen.getByText(/公告证据缺口 4 条 · 本轮未处理 69 只/)).toBeVisible()
  fireEvent.click(screen.getByText(/请求失败 1 只，展开查看原因/))
  expect(screen.getByText("000002 · 巨潮权益资料域名解析失败")).toBeVisible()
  expect(screen.getByText("部分证券权益资料请求失败")).toBeVisible()
})
