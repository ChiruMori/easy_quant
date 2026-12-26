import { useQuery } from "@tanstack/react-query"
import { ChevronLeft, ChevronRight } from "lucide-react"
import { useState } from "react"
import { Link } from "react-router-dom"

import { ErrorState, LoadingState } from "@/components/app-shell"
import { EmptyState } from "@/components/app-shell"
import { IconButton } from "@/components/icon-button"
import { PageNumberButtons } from "@/components/list-pagination"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { localizedLabel } from "@/lib/labels"

import { type JobRecord, listJobs } from "../api"
import { formatBeijingTime } from "../time"

function EquityResult({ job }: { job: JobRecord }) {
  const result = job.result_summary ?? {}
  const failed = Array.isArray(result.failed) ? result.failed.map(String) : []
  const reasons = result.failed_reasons as Record<string, string> | undefined
  const gaps = Number(result.unresolved ?? 0)
  const recent = result.recent_unresolved
  const waiting = job.status === "queued" && result.retry_symbol
  return (
    <div className="max-w-md min-w-56 space-y-1 text-sm break-words whitespace-normal">
      <p>
        已检查 {Number(result.completed ?? 0)} / {Number(result.total)} 只 · 新增权益{" "}
        {Number(result.added ?? 0)} 条
        {Number(result.recovered) > 0 && ` · 重试恢复 ${Number(result.recovered)} 只`}
      </p>
      <p className="text-muted-foreground">
        公告证据缺口 {gaps} 条
        {typeof recent === "number" &&
          gaps > 0 &&
          `（近期 ${recent} 条，窗口外 ${gaps - recent} 条）`}
        {Number(result.deferred) > 0 &&
          ` · ${result.status === "running" ? "待检查" : "本轮未处理"} ${Number(result.deferred)} 只`}
      </p>
      {Boolean(waiting) && (
        <p role="status">
          {String(result.retry_symbol)} · {String(result.retry_reason)}，已安排第{" "}
          {Number(result.retry_number)} / {Number(result.retry_limit)} 次重试（间隔{" "}
          {Number(result.retry_after_seconds)} 秒）
        </p>
      )}
      {failed.length > 0 && (
        <details className="text-destructive">
          <summary className="cursor-pointer">请求失败 {failed.length} 只，展开查看原因</summary>
          {failed.map((symbol) => (
            <p key={symbol}>
              {symbol} · {reasons?.[symbol] ?? "未记录原因"}
            </p>
          ))}
        </details>
      )}
      {job.error_summary?.message && (
        <p className="text-destructive">{job.error_summary.message}</p>
      )}
    </div>
  )
}

export function JobsPage() {
  const [requestedPage, setPage] = useState(1)
  const query = useQuery({
    queryKey: ["admin", "jobs", requestedPage],
    queryFn: () => listJobs(requestedPage),
    refetchInterval: 5000,
  })
  const page = query.data?.page ?? requestedPage
  const totalPages = Math.max(1, Math.ceil((query.data?.total ?? 0) / 20))
  if (query.isLoading) return <LoadingState label="正在加载后台任务" />
  if (query.error)
    return (
      <div className="flex flex-col gap-3">
        <ErrorState title="无法加载后台任务" message={query.error.message} />
        <Button onClick={() => void query.refetch()}>重试</Button>
      </div>
    )
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <h1 className="text-2xl font-semibold">后台任务</h1>
      {query.data?.items.length ? (
        <Table className="min-w-[720px]">
          <TableHeader>
            <TableRow>
              <TableHead>任务类型</TableHead>
              <TableHead>状态</TableHead>
              <TableHead>计划时间（北京时间）</TableHead>
              <TableHead className="text-right">领取次数</TableHead>
              <TableHead>执行结果</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {query.data.items.map((job) => (
              <TableRow key={job.id}>
                <TableCell>
                  {localizedLabel(job.job_type)}
                  {job.live_instance && (
                    <Link
                      className="block max-w-48 truncate font-medium text-primary hover:opacity-80"
                      title={`${job.live_instance.name} · ${job.live_instance.id}`}
                      to={`/live/${job.live_instance.id}`}
                    >
                      {job.live_instance.name || job.live_instance.id}
                    </Link>
                  )}
                </TableCell>
                <TableCell>
                  <Badge variant="secondary">
                    {job.result_summary?.collection && job.status === "queued"
                      ? "采集中（限频等待）"
                      : localizedLabel(job.status)}
                  </Badge>
                  {job.lease_expired && <Badge variant="destructive">租约已过期</Badge>}
                </TableCell>
                <TableCell>{formatBeijingTime(job.available_at)}</TableCell>
                <TableCell className="text-right tabular-nums">{job.attempt_count}</TableCell>
                <TableCell>
                  {(job.result_summary?.collection ? (
                    <div className="max-w-md text-sm whitespace-normal">
                      <p>{String(job.result_summary.message ?? "采集中")}</p>
                      <p className="text-muted-foreground">
                        范围 {Number(job.result_summary.completed_units ?? 0)} /{" "}
                        {Number(job.result_summary.total_units ?? 0)}
                        {" · "}
                        {localizedLabel(String(job.result_summary.dataset_key ?? ""))}{" "}
                        {String(job.result_summary.report_period ?? "")}
                        {" · 第 "}
                        {Number(job.result_summary.page ?? 1)} 页{" · 保存 "}
                        {Number(job.result_summary.record_count ?? 0)} 条{" · 未变化 "}
                        {Number(job.result_summary.unchanged_count ?? 0)} 条
                      </p>
                      {job.error_summary?.message && (
                        <p className="text-destructive">{job.error_summary.message}</p>
                      )}
                      {Array.isArray(job.result_summary.failed_datasets) &&
                        job.result_summary.failed_datasets.length > 0 && (
                          <details className="text-destructive">
                            <summary className="cursor-pointer">
                              失败范围{" "}
                              {Number(
                                job.result_summary.failed_count ??
                                  job.result_summary.failed_datasets.length,
                              )}{" "}
                              个；展开查看（最多20项）
                            </summary>
                            {job.result_summary.failed_datasets.map((item, index) => {
                              const failure = item as Record<string, unknown>
                              return (
                                <div key={index} className="mt-1 break-words">
                                  <p>
                                    {localizedLabel(String(failure.dataset ?? ""))}{" "}
                                    {String(failure.period ?? "")} {String(failure.symbol ?? "")}：
                                    {String(failure.message ?? "采集失败")}
                                  </p>
                                  {Array.isArray(failure.attempts) &&
                                    failure.attempts.map((raw, attemptIndex) => {
                                      const attempt = raw as Record<string, unknown>
                                      return (
                                        <p key={attemptIndex} className="text-sm">
                                          {String(attempt.source_key ?? "")} ·{" "}
                                          {String(attempt.symbol ?? "")} ·{" "}
                                          {String(attempt.message ?? "来源失败")}
                                        </p>
                                      )
                                    })}
                                </div>
                              )
                            })}
                            <p>成功数据已保留，可在定时任务中重新运行补采。</p>
                          </details>
                        )}
                    </div>
                  ) : null) ||
                    (job.job_type !== "tdx-equity-enrichment" && job.error_summary?.message) ||
                    (job.lease_expired ? "等待 worker 重新领取；请检查 worker 日志" : null) ||
                    (job.result_summary?.skipped ? String(job.result_summary.skipped) : null) ||
                    (job.job_type === "tdx-equity-enrichment" &&
                    job.result_summary?.total !== undefined ? (
                      <EquityResult job={job} />
                    ) : job.job_type === "tdx-daily-update" && job.result_summary ? (
                      job.result_summary.message ? (
                        String(job.result_summary.message)
                      ) : (
                        `更新 ${Number(job.result_summary.imported_days ?? 0)} 日 / ${Number(job.result_summary.imported_rows ?? 0)} 条；未变化 ${Number(job.result_summary.unchanged_days ?? 0)} 日；休市 ${Number(job.result_summary.closed_days ?? 0)} 日`
                      )
                    ) : job.job_type === "index-daily-update" && job.result_summary ? (
                      `同步 ${Number(job.result_summary.record_count ?? 0)} 条 · 截至 ${String(job.result_summary.end_day ?? "—")}`
                    ) : (
                      job.error_summary?.message || "—"
                    ))}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      ) : (
        <EmptyState title="暂无后台任务" message="数据拉取、回测和通知任务会显示在这里。" />
      )}
      {query.data && query.data.total > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-muted-foreground">
            共 {query.data.total} 个任务 · 第 {page} / {totalPages} 页 · 按计划时间倒序
          </p>
          <nav aria-label="后台任务分页" className="flex flex-wrap items-center gap-2">
            <IconButton
              icon={ChevronLeft}
              label="上一页"
              disabled={page <= 1}
              onClick={() => setPage(page - 1)}
            />
            <PageNumberButtons page={page} totalPages={totalPages} onChange={setPage} />
            <IconButton
              icon={ChevronRight}
              label="下一页"
              disabled={page >= totalPages}
              onClick={() => setPage(page + 1)}
            />
          </nav>
          <form
            className="flex items-center gap-2"
            onSubmit={(event) => {
              event.preventDefault()
              setPage(
                Math.max(
                  1,
                  Math.min(totalPages, Number(new FormData(event.currentTarget).get("page")) || 1),
                ),
              )
            }}
          >
            <Input
              name="page"
              aria-label="跳转页码"
              type="number"
              min={1}
              max={totalPages}
              className="w-20"
              required
            />
            <Button type="submit" variant="outline" size="sm">
              跳转
            </Button>
          </form>
        </div>
      )}
    </div>
  )
}
