import { useQuery } from "@tanstack/react-query"
import { ArrowDown, ArrowUp, ArrowUpDown, Info } from "lucide-react"
import { useRef, useState } from "react"
import { Link, useParams } from "react-router-dom"

import { PageHeader } from "@/components/page-header"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { apiRequest } from "@/lib/api/client"

import { MarketPagination } from "../components/market-pagination"

type Tag = { code: string; name: string; kind: string }
type Member = {
  symbol: string
  name: string
  industry: string
  day: string | null
  updated: string
  metrics: Record<string, number>
}
export function BoardTags({ symbol }: { symbol: string }) {
  const q = useQuery({
    queryKey: ["board-tags", symbol],
    queryFn: () => apiRequest<Tag[]>("/market-data/board-tags/" + symbol),
  })
  if (q.isLoadingError)
    return (
      <Button variant="outline" onClick={() => q.refetch()}>
        板块加载失败，重试
      </Button>
    )
  return (
    <div className="flex flex-wrap gap-1">
      {q.isLoading
        ? "加载板块…"
        : q.data?.map((t) => (
            <Link key={t.code} to={"/boards/" + t.code}>
              <Badge variant="secondary">
                {t.kind} · {t.name}
              </Badge>
            </Link>
          ))}
    </div>
  )
}
const periods = ["1", "5", "10", "20", "30"]
function Rule({ metric }: { metric: string }) {
  const rule = periods.includes(metric)
    ? "以最新交易日收盘价除以 " + metric + " 个交易日前的收盘价，减 1 后转为百分比。"
    : labels[metric]
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button
          type="button"
          aria-label={title(metric) + "计算规则"}
          className="inline-flex size-6 shrink-0 items-center justify-center rounded-full text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:ring-2"
        >
          <Info className="size-3.5" />
        </button>
      </TooltipTrigger>
      <TooltipContent className="max-w-64 leading-5">{rule}</TooltipContent>
    </Tooltip>
  )
}
const labels: Record<string, string> = {
  CS: "（收盘价 ÷ 5 日均价 − 1）× 100%",
  SM: "（5 日均价 ÷ 20 日均价 − 1）× 100%",
  ML: "（20 日均价 ÷ 60 日均价 − 1）× 100%",
  bias: "（收盘价 ÷ 20 日均价 − 1）× 100%",
  VCS: "（当日成交量 ÷ 5 日均量 − 1）× 100%",
  VSM: "（5 日均量 ÷ 20 日均量 − 1）× 100%",
  VML: "（20 日均量 ÷ 60 日均量 − 1）× 100%",
  RSI: "近 14 个交易日收盘价上涨额之和 ÷ 每日收盘价变化绝对值之和 × 100。",
  RPS: "本地股票中 20 日涨幅不高于该股的有效样本数 ÷ 全部有效样本数 × 100。",
  DY: "直接读取最新可见分红方案披露的股息率，单位为百分比。",
  ROE_TTM: "最近四个季度的归母净利润合计 ÷ 同期末股东权益 × 100%。",
  SCTR: "5、20、30 日涨幅按 20%、30%、50% 加权，再按板块内有效样本计算百分位，同分取上界。",
  MFI: "典型价为最高、最低、收盘价的均值。按典型价涨跌分类，近 14 日上涨资金流 ÷ 涨跌资金流总额 × 100，资金流为典型价乘成交量。",
  RS: "个股 20 日涨幅减去同期上证指数涨幅，单位为百分点。",
}
const title = (k: string) =>
  periods.includes(k)
    ? k + "日"
    : (({ SM: "S/M", ML: "M/L", bias: "乖离率" } as Record<string, string>)[k] ?? k)
function metricCell(x: number | undefined, k: string) {
  const rank = ["RSI", "RPS", "MFI", "SCTR"].includes(k)
  const delta = x === undefined ? 0 : rank ? x - 50 : x
  const strength = Math.abs(delta) / (rank ? 50 : Math.abs(delta) + 6)
  const style = delta
    ? {
        backgroundColor:
          "rgb(" +
          (delta > 0 ? "239 68 68" : "16 185 129") +
          " / " +
          (0.05 + 0.22 * strength) +
          ")",
      }
    : undefined
  return (
    <TableCell
      key={k}
      style={style}
      className={
        "text-right tabular-nums " +
        (delta > 0
          ? "text-red-900 dark:text-red-100"
          : delta < 0
            ? "text-emerald-900 dark:text-emerald-100"
            : "")
      }
    >
      {x === undefined
        ? "—"
        : k === "watch"
          ? x.toLocaleString("zh-CN", { maximumFractionDigits: 4 })
          : x.toFixed(2) + (rank || k === "RS" ? "" : "%")}
    </TableCell>
  )
}
export function BoardPage({ watch = false }: { watch?: boolean }) {
  const { code } = useParams()
  const q = useQuery({
    queryKey: [watch ? "watch" : "board", code],
    queryFn: () =>
      apiRequest<
        Tag & {
          members: Member[]
          description?: string
          tags?: string
          example?: string
          show?: boolean
          day?: string
        }
      >((watch ? "/market-data/watches/" : "/market-data/boards/") + code),
  })
  const [cols, setCols] = useState(["CS", "SM", "RPS", "RSI"])
  const [sort, setSort] = useState("1")
  const [page, setPage] = useState(1)
  const tableStart = useRef<HTMLDivElement>(null)
  const pageSize = 100
  const [order, setOrder] = useState(-1)
  if (q.isLoadingError) return <Button onClick={() => q.refetch()}>板块加载失败，点击重试</Button>
  if (!q.data)
    return (
      <div role="status" className="h-48 animate-pulse rounded-xl bg-muted p-6">
        正在加载板块行情…
      </div>
    )
  const { members: raw, name, kind } = q.data
  const momentum = (m: Member) =>
    m.metrics["5"] * 0.2 + m.metrics["20"] * 0.3 + m.metrics["30"] * 0.5
  const scores = raw
    .map(momentum)
    .filter(Number.isFinite)
    .sort((a, b) => a - b)
  const ranks = new Map(scores.map((v, i) => [v, (100 * (i + 1)) / scores.length]))
  const members = raw.map((m): Member => {
    const score = ranks.get(momentum(m))
    return score === undefined ? m : { ...m, metrics: { ...m.metrics, SCTR: score } }
  })
  const numbers = (k: string) =>
    members.flatMap((m) => (m.metrics[k] === undefined ? [] : [m.metrics[k]]))
  const daily = numbers("1")
  const breadth = daily.length ? (daily.filter((x) => x > 0).length / daily.length) * 100 : null
  const rows = [...members].sort((a, b) => {
    const x = a.metrics[sort],
      y = b.metrics[sort]
    return x === undefined ? Number(y !== undefined) : y === undefined ? -1 : order * (x - y)
  })
  const current = Math.min(page, Math.max(1, Math.ceil(rows.length / pageSize)))
  const sortHeader = (k: string) => {
    const active = sort === k
    const Icon = active ? (order === 1 ? ArrowUp : ArrowDown) : ArrowUpDown
    return (
      <TableHead
        key={k}
        className="text-right"
        aria-sort={active ? (order === 1 ? "ascending" : "descending") : "none"}
      >
        <button
          className="inline-flex items-center gap-1"
          onClick={() => {
            setOrder(active ? -order : -1)
            setPage(1)
            setSort(k)
          }}
        >
          {k === "watch" ? "指标值" : title(k)}
          <Icon
            aria-hidden
            className={active ? "size-4 text-primary" : "size-3.5 text-muted-foreground"}
          />
        </button>
      </TableHead>
    )
  }
  const up = daily.filter((x) => x > 0).length
  const down = daily.filter((x) => x < 0).length
  const strength =
    breadth === null ? "暂无强度" : breadth >= 60 ? "偏强" : breadth <= 40 ? "偏弱" : "均衡"
  const tile = (k: string) => {
    const xs = numbers(k)
    const mean = xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null
    return (
      <div key={k} className="space-y-1">
        <div className="flex items-center text-xs text-muted-foreground">
          {title(k)}
          <Rule metric={k} />
        </div>
        <div
          className={
            "text-base font-semibold tabular-nums sm:text-lg " +
            (mean && mean > 0
              ? "text-red-600 dark:text-red-400"
              : mean && mean < 0
                ? "text-emerald-600 dark:text-emerald-400"
                : "")
          }
        >
          {mean === null ? "—" : (mean > 0 ? "+" : "") + mean.toFixed(2) + "%"}
        </div>
        <div className="text-xs text-muted-foreground">{xs.length} 只</div>
      </div>
    )
  }
  return (
    <div className="min-w-0 space-y-4">
      <PageHeader
        title={name}
        description={`${kind} · ${code} · ${members.length} 只成分股`}
        actions={
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
            <span>行情 {members[0]?.day ?? q.data.day ?? "暂无"}</span>
            <span>
              {watch ? "观测" : "东方财富"} · 更新 {members[0]?.updated.slice(0, 10) ?? "—"}
            </span>
          </div>
        }
      />
      {watch && <p className="break-words whitespace-pre-wrap">{q.data.description}</p>}
      {watch && q.data.tags && (
        <div className="flex flex-wrap gap-2">
          {Array.from(
            new Set(
              q.data.tags
                .split(/[,，]/)
                .map((t) => t.trim())
                .filter(Boolean),
            ),
          ).map((tag) => (
            <Badge variant="secondary" key={tag}>
              {tag}
            </Badge>
          ))}
        </div>
      )}
      {watch && !members.length && <p>{q.data.day ? "本期无入选股票" : "等待首次执行"}</p>}
      <Card className="gap-0 overflow-hidden py-0">
        <div className="grid lg:grid-cols-[minmax(15rem,1fr)_2fr]">
          <div className="flex flex-col justify-center gap-4 border-b bg-muted/35 p-5 lg:border-r lg:border-b-0">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-medium">当日上涨占比</h2>
              <Badge variant="outline" className="bg-background">
                {strength}
              </Badge>
            </div>
            <div className="flex flex-wrap items-baseline gap-2">
              <strong className="text-3xl tracking-tight tabular-nums">
                {breadth === null ? "—" : breadth.toFixed(1) + "%"}
              </strong>
              <span className="text-xs text-muted-foreground">有效样本 {daily.length} 只</span>
            </div>
            <div className="space-y-2">
              <div className="flex h-2 overflow-hidden rounded-full bg-muted" aria-hidden>
                <div className="bg-red-500" style={{ flex: up }} />
                <div className="bg-slate-400" style={{ flex: daily.length - up - down }} />
                <div className="bg-emerald-500" style={{ flex: down }} />
              </div>
              <div className="flex justify-between text-xs tabular-nums">
                <span className="text-red-600 dark:text-red-400">上涨 {up}</span>
                <span>平盘 {daily.length - up - down}</span>
                <span className="text-emerald-600 dark:text-emerald-400">下跌 {down}</span>
              </div>
            </div>
            <p className="text-xs text-muted-foreground">
              涨幅超过 7% 的有
              <strong className="text-foreground">{daily.filter((x) => x > 7).length} 只</strong>
            </p>
            <section className="mt-1 border-t pt-3 text-muted-foreground">
              <h3 className="text-xs font-medium">统计口径</h3>
              <p className="mt-2 max-w-xl text-xs leading-5">
                未复权日线等权平均，除权除息可能影响涨幅。每项下方标注有效样本数。上涨占比 ≥60%
                偏强，≤40% 偏弱，其余为均衡。
              </p>
            </section>
          </div>
          <div className="divide-y px-5">
            <section className="space-y-2 py-4">
              <h2 className="text-sm font-medium">区间涨跌幅</h2>
              <div className="grid grid-cols-3 gap-y-3 sm:grid-cols-5">{periods.map(tile)}</div>
            </section>
            <section className="space-y-2 py-4">
              <h2 className="text-sm font-medium">均线与乖离</h2>
              <div className="grid grid-cols-2 gap-y-3 sm:grid-cols-4">
                {["CS", "SM", "ML", "bias"].map(tile)}
              </div>
            </section>
          </div>
        </div>
        <div className="flex flex-wrap items-start gap-x-6 gap-y-2 border-t px-5 py-3 text-sm">
          <section className="w-full min-w-0">
            <h2 className="font-medium">策略示例</h2>
            <pre className="my-2 rounded-md bg-muted p-3 text-xs break-all whitespace-pre-wrap">
              {watch ? q.data.example : `stocks = context.board_members("${code}")`}
            </pre>
            <p className="max-w-xl text-xs leading-5 text-muted-foreground">
              {watch
                ? "观测结果仅展示，策略无法读取。"
                : "板块成分随同步变化。仅保留最新快照，函数只读取决策时点可见的成分。将当前名单用于更早的回测会引入未来信息。"}
            </p>
          </section>
        </div>
      </Card>
      <details className="rounded-xl border bg-card px-4 py-3">
        <summary className="cursor-pointer text-sm font-medium">选择指标列 · 指标说明</summary>
        <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-5">
          {Object.keys(labels).map((k) => (
            <div
              key={k}
              className="flex items-center justify-between rounded-md border px-2 py-1 text-sm has-checked:border-primary/40 has-checked:bg-primary/5"
            >
              <label className="flex flex-1 cursor-pointer items-center gap-2">
                <input
                  type="checkbox"
                  className="accent-primary"
                  checked={cols.includes(k)}
                  onChange={(e) => {
                    setCols(e.target.checked ? [...cols, k] : cols.filter((c) => c !== k))
                    if (sort === k) {
                      setSort("1")
                      setPage(1)
                    }
                  }}
                />
                {title(k)}
              </label>
              <Rule metric={k} />
            </div>
          ))}
        </div>
      </details>
      <div ref={tableStart} className="scroll-mt-20">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>证券</TableHead>
              {q.data.show && sortHeader("watch")}
              <TableHead>行业</TableHead>
              {[...periods, ...cols].map(sortHeader)}
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.slice((current - 1) * pageSize, current * pageSize).map((m) => (
              <TableRow key={m.symbol}>
                <TableCell>
                  <Link
                    className="text-primary"
                    to={"/instruments/" + m.symbol}
                    state={{ from: (watch ? "/watches/" : "/boards/") + code }}
                  >
                    {m.name} {m.symbol}
                  </Link>
                </TableCell>
                {q.data.show && metricCell(m.metrics.watch, "watch")}
                <TableCell>{m.industry || "—"}</TableCell>
                {[...periods, ...cols].map((k) => metricCell(m.metrics[k], k))}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      {rows.length > 0 && (
        <MarketPagination
          key={current}
          page={current}
          pageSize={pageSize}
          total={rows.length}
          busy={false}
          onPage={(target) => {
            setPage(target)
            tableStart.current?.scrollIntoView({ block: "start" })
          }}
        />
      )}
    </div>
  )
}
