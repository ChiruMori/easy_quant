import { useQuery } from "@tanstack/react-query"
import { useState } from "react"
import { Link, useParams } from "react-router-dom"

import { PageHeader } from "@/components/page-header"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { apiRequest } from "@/lib/api/client"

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
  if (q.error)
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
const labels: Record<string, string> = {
  CS: "收盘 / 5日均价",
  SM: "5 / 20日均价",
  ML: "20 / 60日均价",
  bias: "收盘 / 20日均价",
  VCS: "成交量 / 5日均量",
  VSM: "5 / 20日均量",
  VML: "20 / 60日均量",
  RSI: "14日上涨额占绝对变动比",
  RPS: "20日涨幅全市场百分位",
  DY: "最新可见分红方案股息率",
  ROE_TTM: "滚动归母净利润 / 期末权益",
  SCTR: "自定义板块内强度百分位，5/20/30日涨幅权重 20/30/50%",
  MFI: "14日典型价资金流量指数",
  RS: "20日相对上证指数超额百分点",
}
const title = (k: string) =>
  periods.includes(k)
    ? k + "日"
    : (({ SM: "S/M", ML: "M/L", bias: "乖离率" } as Record<string, string>)[k] ?? k)
function value(x: number | undefined, k: string) {
  if (x === undefined) return "—"
  const rank = ["RSI", "RPS", "MFI", "SCTR"].includes(k)
  const delta = rank ? x - 50 : x
  return (
    <span
      className={
        delta > 0
          ? "rounded bg-red-500/10 px-1 text-red-600"
          : delta < 0
            ? "rounded bg-emerald-500/10 px-1 text-emerald-600"
            : ""
      }
    >
      {x.toFixed(2)}
      {rank || k === "RS" ? "" : "%"}
    </span>
  )
}
export function BoardPage() {
  const { code } = useParams()
  const q = useQuery({
    queryKey: ["board", code],
    queryFn: () => apiRequest<Tag & { members: Member[] }>("/market-data/boards/" + code),
  })
  const [cols, setCols] = useState(["CS", "SM", "RPS", "RSI"])
  const [sort, setSort] = useState("1")
  const [limit, setLimit] = useState(100)
  const [order, setOrder] = useState(-1)
  if (q.error) return <Button onClick={() => q.refetch()}>板块加载失败，点击重试</Button>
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
  return (
    <div className="min-w-0 space-y-4">
      <PageHeader
        title={name}
        description={`东方财富 · ${kind} ${code} · 本地成分 ${members.length} 只 · 更新 ${members[0].updated.slice(0, 10)} · 行情 ${members[0].day ?? "暂无"}`}
      />
      <Card>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap items-center gap-3">
            <strong>
              {breadth === null
                ? "暂无强度"
                : (breadth >= 60 ? "偏强" : breadth <= 40 ? "偏弱" : "均衡") +
                  " · 上涨 " +
                  breadth.toFixed(1) +
                  "%"}
            </strong>
            <Badge variant="secondary">
              涨超 7% {daily.filter((x) => x > 7).length} / {daily.length} 只
            </Badge>
          </div>
          <div className="grid grid-cols-3 gap-3 lg:grid-cols-9">
            {[...periods, "CS", "SM", "ML", "bias"].map((k) => {
              const xs = numbers(k)
              return (
                <div key={k} className="space-y-1 text-sm">
                  <div className="text-muted-foreground">
                    {title(k)} · {xs.length}
                  </div>
                  <strong>
                    {value(xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : undefined, k)}
                  </strong>
                </div>
              )
            })}
          </div>
          <p className="text-xs text-muted-foreground">
            按本地未复权日线等权平均，标题旁为有效样本数。除权除息可能影响涨幅。有效日涨幅中上涨占比
            ≥60% 偏强，≤40% 偏弱。
          </p>
          <details>
            <summary className="cursor-pointer text-sm">策略示例 · 当前成分快照</summary>
            <p className="text-sm">仅供当前研究，历史回测使用此名单会引入未来信息。</p>
            <pre className="max-h-36 overflow-auto text-xs break-all whitespace-pre-wrap">
              stocks = {JSON.stringify(members.map((m) => m.symbol))}
            </pre>
          </details>
        </CardContent>
      </Card>
      <details>
        <summary className="cursor-pointer text-sm">选择指标列 · 指标说明</summary>
        <p className="text-xs">均线比值均减一后按百分比展示。点击列名切换排序。</p>
        <div className="grid gap-2 py-3 text-sm sm:grid-cols-2 lg:grid-cols-3">
          {Object.entries(labels).map(([k, v]) => (
            <label key={k}>
              <input
                type="checkbox"
                checked={cols.includes(k)}
                onChange={(e) => {
                  setCols(e.target.checked ? [...cols, k] : cols.filter((c) => c !== k))
                  if (sort === k) setSort("1")
                }}
              />{" "}
              {title(k)} · {v}
            </label>
          ))}
        </div>
      </details>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>证券</TableHead>
            <TableHead>行业</TableHead>
            {[...periods, ...cols].map((k) => (
              <TableHead key={k} className="text-right">
                <button
                  onClick={() => {
                    setOrder(sort === k ? -order : -1)
                    setSort(k)
                  }}
                >
                  {title(k)}
                  {sort === k ? (order === 1 ? " ↑" : " ↓") : ""}
                </button>
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.slice(0, limit).map((m) => (
            <TableRow key={m.symbol}>
              <TableCell>
                <Link
                  className="text-primary"
                  to={"/instruments/" + m.symbol}
                  state={{ from: "/boards/" + code }}
                >
                  {m.name} {m.symbol}
                </Link>
              </TableCell>
              <TableCell>{m.industry || "—"}</TableCell>
              {[...periods, ...cols].map((k) => (
                <TableCell key={k} className="text-right tabular-nums">
                  {value(m.metrics[k], k)}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
      {rows.length > limit && (
        <Button variant="outline" onClick={() => setLimit(limit + 100)}>
          加载更多（已显示 {limit} / {rows.length}）
        </Button>
      )}
    </div>
  )
}
