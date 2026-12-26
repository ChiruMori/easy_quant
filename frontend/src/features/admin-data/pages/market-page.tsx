import { useQuery } from "@tanstack/react-query"
import { Link, useSearchParams } from "react-router-dom"

import { PageHeader } from "@/components/page-header"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { apiRequest } from "@/lib/api/client"

import { useIndustries } from "../api"
import type { MarketDataCoverage } from "../types"

function Overview() {
  const quotes = useQuery({
    queryKey: ["market-overview"],
    queryFn: () =>
      apiRequest<{
        indices: { symbol: string; name: string; price: number; change: number; time: string }[]
        counts: number[]
      }>("/market-data/overview"),
    refetchInterval: 60000,
    retry: false,
  })
  const counts = quotes.data?.counts ?? []
  const colors = ["#047857", "#16a34a", "#94a3b8", "#ef4444", "#b91c1c"]
  return (
    <Card>
      <CardContent className="space-y-4">
        <div className="grid grid-cols-3 gap-2">
          {["上证指数", "深证成指", "创业板指"].map((name, i) => {
            const q = quotes.data?.indices.find((x) => x.name === name)
            return (
              <Link
                key={name}
                state={{ from: "/market" }}
                to={"/instruments/" + ["sh000001", "sz399001", "sz399006"][i]}
                className="text-sm"
              >
                {name}
                <div
                  className="flex flex-wrap items-baseline gap-x-2 tabular-nums"
                  style={{ color: q?.change ? colors[q.change > 0 ? 3 : 1] : undefined }}
                >
                  <strong className="text-lg sm:text-2xl">{q?.price.toFixed(2) ?? "—"}</strong>
                  {q && (q.change > 0 ? "+" : "") + q.change.toFixed(2) + "%"}
                </div>
              </Link>
            )
          })}
        </div>
        {counts.length > 0 && (
          <>
            <div className="flex h-2 overflow-hidden rounded-full">
              {counts.map((n, i) => (
                <span key={colors[i]} style={{ flex: n, background: colors[i] }} />
              ))}
            </div>
            <div className="flex flex-wrap justify-between gap-2 text-xs">
              {["跌停", "下跌", "平盘", "上涨", "涨停"].map((label, i) => (
                <span key={label} style={{ color: colors[i] }}>
                  {label} {counts[i]}
                </span>
              ))}
            </div>
          </>
        )}
        <p className="text-xs text-muted-foreground">
          {quotes.isLoading
            ? "正在获取行情…"
            : quotes.isError
              ? "行情暂不可用，稍后自动重试"
              : quotes.data?.indices[0]?.time.replace(
                  /^(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})$/,
                  "$1-$2-$3 $4:$5:$6",
                ) +
                " · " +
                (counts.length ? "当日有效报价 · 每分钟刷新" : "涨跌分布暂不可用")}
        </p>
      </CardContent>
    </Card>
  )
}
export function MarketPage() {
  const [params, set] = useSearchParams()
  const tab = ["indices", "etfs"].includes(params.get("tab") ?? "") ? params.get("tab")! : "stocks"
  const stock = tab === "stocks",
    search = params.get("search") ?? "",
    page = Number(params.get("page")) || 1
  const industry = params.get("industry")
  const industries = useIndustries(stock || !!industry)
  const query = new URLSearchParams({
    page: String(page),
    search,
    instrument_type: "stock",
    status: params.get("status") ?? "",
  })
  const path = stock ? "coverage?" + query : tab
  const result = useQuery({
    queryKey: ["market", path],
    queryFn: () => apiRequest<MarketDataCoverage>("/market-data/" + path),
    enabled: !industry,
  })
  const members = Object.entries(industries.data ?? {}).filter(([, v]) => v.code === industry)
  const rows = industry
    ? members.map(([symbol, v]) => ({
        symbol,
        name: v.security,
        first_trading_day: "",
        last_trading_day: "",
        record_count: null,
      }))
    : (result.data?.items ?? []).filter((r) => stock || (r.symbol + r.name).includes(search))
  const update = (key: string, value: string) => {
    const next = new URLSearchParams(params)
    next.set(key, value)
    if (key !== "page") next.delete("page")
    set(next, { replace: true })
  }
  return (
    <div className="flex min-w-0 flex-col gap-5">
      <PageHeader
        title={industry ? (members[0]?.[1].name ?? "行业") + " · 成分证券" : "数据检索"}
        description={
          industry
            ? "申万一级行业 · 当前可见的成分证券"
            : "查看市场涨跌分布，按代码或名称查找历史行情。"
        }
      />
      {industry ? (
        <Link to="/market">返回数据检索</Link>
      ) : (
        <>
          <Overview />
          <Tabs value={tab} onValueChange={(tab) => set({ tab })}>
            <TabsList>
              <TabsTrigger value="stocks">股票</TabsTrigger>
              <TabsTrigger value="indices">指数</TabsTrigger>
              <TabsTrigger value="etfs">ETF</TabsTrigger>
            </TabsList>
          </Tabs>
          <div className="flex min-w-0 gap-2">
            <Input
              aria-label="搜索代码或名称"
              placeholder="搜索代码或名称"
              value={search}
              onChange={(e) => update("search", e.target.value)}
            />
            {stock && (
              <select
                className="rounded-md border bg-background text-sm"
                aria-label="同步状态"
                value={params.get("status") ?? ""}
                onChange={(e) => update("status", e.target.value)}
              >
                <option value="">全部状态</option>
                {["完全同步", "部分同步", "数据不足", "未同步", "已停牌", "已退市", "数据落后"].map(
                  (v) => (
                    <option key={v}>{v}</option>
                  ),
                )}
              </select>
            )}
          </div>
        </>
      )}
      {industries.error && stock && <p role="alert">行业数据暂不可用</p>}
      {result.isError ? (
        <p role="alert">
          列表读取失败 <Button onClick={() => result.refetch()}>重试</Button>
        </p>
      ) : result.isLoading || (industry && industries.isLoading) ? (
        <p>正在加载…</p>
      ) : !rows.length ? (
        <p>暂无匹配证券</p>
      ) : (
        <Card className="min-w-0 py-2">
          <CardContent className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>代码 · 名称</TableHead>
                  {stock && <TableHead>申万行业</TableHead>}
                  {!industry && (
                    <>
                      {stock && <TableHead>同步状态</TableHead>}
                      <TableHead>首日</TableHead>
                      <TableHead>最近交易日</TableHead>
                      {!stock && <TableHead>收盘</TableHead>}
                      <TableHead>日线条数</TableHead>
                    </>
                  )}
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((r) => {
                  const sector = industries.data?.[r.symbol]
                  return (
                    <TableRow key={r.symbol}>
                      <TableCell>
                        <Link
                          className="font-medium text-primary hover:underline"
                          to={"/instruments/" + r.symbol}
                          state={{ from: "/market?" + params }}
                        >
                          {r.symbol} {r.name}
                        </Link>
                      </TableCell>
                      {stock && (
                        <TableCell>
                          {sector?.code ? (
                            <Link to={"/market?industry=" + encodeURIComponent(sector.code)}>
                              {sector.name}
                            </Link>
                          ) : (
                            "—"
                          )}
                        </TableCell>
                      )}
                      {!industry && (
                        <>
                          {stock && (
                            <TableCell>
                              {"sync_status" in r ? String(r.sync_status) : "—"}
                            </TableCell>
                          )}
                          <TableCell>{r.first_trading_day || "—"}</TableCell>
                          <TableCell>{r.last_trading_day || "—"}</TableCell>
                          {!stock && (
                            <TableCell>
                              {"last_close" in r && r.last_close ? Number(r.last_close) : "—"}
                            </TableCell>
                          )}
                          <TableCell>{r.record_count}</TableCell>
                        </>
                      )}
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
      {stock && !industry && result.data && (
        <div className="flex items-center justify-end gap-3 text-sm">
          共 {result.data.total} 条
          <Button disabled={page <= 1} onClick={() => update("page", String(page - 1))}>
            上一页
          </Button>
          {page}
          <Button
            disabled={page * result.data.page_size >= result.data.total}
            onClick={() => update("page", String(page + 1))}
          >
            下一页
          </Button>
        </div>
      )}
    </div>
  )
}
