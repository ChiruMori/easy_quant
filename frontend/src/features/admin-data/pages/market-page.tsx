import { useQuery } from "@tanstack/react-query"
import { Link, useSearchParams } from "react-router-dom"

import { PageHeader } from "@/components/page-header"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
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
        refresh_after: number
      }>("/market-data/overview"),
    refetchInterval: (query) =>
      query.state.error ? 60000 : (query.state.data?.refresh_after ?? 60) * 1000,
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
                (counts.length
                  ? (quotes.data?.refresh_after ?? 0) > 60
                    ? "收盘行情 · 下个交易日盘前刷新"
                    : "当日有效报价 · 盘中每分钟刷新"
                  : "涨跌分布暂不可用")}
        </p>
      </CardContent>
    </Card>
  )
}
export function MarketPage() {
  const [params, set] = useSearchParams()
  const tab = ["indices", "etfs"].includes(params.get("tab") ?? "") ? params.get("tab")! : "stocks"
  const stock = tab === "stocks",
    search = params.get("search") ?? ""
  const industry = params.get("industry")
  const industries = useIndustries(stock || !!industry, industry)
  const query = new URLSearchParams({
    search,
    instrument_type: "stock",
    status: params.get("status") ?? "",
  })
  const path = (stock ? "coverage" : tab) + "?" + query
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
        last_close: null,
        previous_close: null,
      }))
    : (result.data?.items ?? [])
  return (
    <div className="flex min-w-0 flex-col gap-5">
      <PageHeader
        title={industry ? (members[0]?.[1].name ?? "行业") + " · 成分证券" : "数据检索"}
        description={
          industry
            ? "当前可见分类，缺失层级显示 —。历史按计入日次日重建，后续按采集时间追加。未核实首次公告时点，可能有修订或滞后。用当前成分回测过去会引入未来信息。"
            : "显示前 20 项，输入完整代码或名称可缩小范围。"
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
          <form
            key={tab + params.toString()}
            className="grid grid-cols-2 gap-2 sm:flex"
            onSubmit={(event) => {
              event.preventDefault()
              const form = new FormData(event.currentTarget)
              const status = String(form.get("status") || "all")
              set({
                tab,
                search: String(form.get("search") || "").trim(),
                ...(status === "all" ? {} : { status }),
              })
            }}
          >
            <Input
              name="search"
              className="col-span-2 min-w-0 sm:flex-1"
              aria-label="搜索代码或名称"
              placeholder="搜索代码或名称"
              defaultValue={search}
            />
            {stock && (
              <Select name="status" defaultValue={params.get("status") || "all"}>
                <SelectTrigger aria-label="同步状态" className="w-full sm:w-40">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">全部状态</SelectItem>
                  {[
                    "完全同步",
                    "部分同步",
                    "数据不足",
                    "未同步",
                    "已停牌",
                    "已退市",
                    "数据落后",
                  ].map((v) => (
                    <SelectItem key={v} value={v}>
                      {v}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            )}
            <Button type="submit" className={stock ? "" : "col-span-2"}>
              搜索
            </Button>
          </form>
        </>
      )}
      {industries.error && stock && (
        <p role="alert">
          行业数据暂不可用{" "}
          <Button variant="outline" onClick={() => industries.refetch()}>
            重试
          </Button>
        </p>
      )}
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
                  {industry ? (
                    <>
                      <TableHead>申万一级</TableHead>
                      <TableHead>申万二级</TableHead>
                      <TableHead>申万三级</TableHead>
                    </>
                  ) : (
                    stock && <TableHead>申万行业</TableHead>
                  )}
                  {industry && <TableHead>行业与概念</TableHead>}
                  {!industry && (
                    <>
                      <TableHead>最近交易日</TableHead>
                      <TableHead className="text-right">收盘价</TableHead>
                      <TableHead className="text-right">涨跌幅</TableHead>
                    </>
                  )}
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((r) => {
                  const change =
                    r.last_close && Number(r.previous_close) > 0
                      ? (Number(r.last_close) / Number(r.previous_close) - 1) * 100
                      : null
                  const sector = industries.data?.[r.symbol]
                  return (
                    <TableRow key={r.symbol}>
                      <TableCell>
                        <Link
                          className="font-medium text-blue-600 hover:underline dark:text-blue-400"
                          to={"/instruments/" + r.symbol}
                          state={{ from: "/market?" + params }}
                        >
                          {r.symbol} {r.name}
                        </Link>
                      </TableCell>
                      {industry ? (
                        <>
                          <TableCell>{sector?.name}</TableCell>
                          <TableCell>{sector?.second || "—"}</TableCell>
                          <TableCell>{sector?.third || "—"}</TableCell>
                        </>
                      ) : (
                        stock && (
                          <TableCell>
                            {sector?.code ? (
                              <Link
                                className="font-medium text-blue-600 hover:underline dark:text-blue-400"
                                to={"/market?industry=" + encodeURIComponent(sector.code)}
                              >
                                {sector.name}
                              </Link>
                            ) : (
                              "—"
                            )}
                          </TableCell>
                        )
                      )}
                      {industry && (
                        <TableCell className="whitespace-normal">
                          <div className="flex min-w-52 flex-wrap gap-1">
                            {sector?.tags?.length
                              ? sector.tags.map((tag) => (
                                  <Link key={tag.code} to={"/boards/" + tag.code} title={tag.kind}>
                                    <Badge variant="secondary" className="hover:bg-accent">
                                      {tag.name}
                                    </Badge>
                                  </Link>
                                ))
                              : "—"}
                            {!!sector?.extra && (
                              <Link
                                to={"/instruments/" + r.symbol}
                                state={{ from: "/market?" + params }}
                                aria-label={"查看其余 " + sector.extra + " 个板块"}
                              >
                                <Badge variant="outline">+{sector.extra}</Badge>
                              </Link>
                            )}
                          </div>
                        </TableCell>
                      )}
                      {!industry && (
                        <>
                          <TableCell>{r.last_trading_day || "—"}</TableCell>
                          <TableCell className="text-right tabular-nums">
                            {r.last_close ? Number(r.last_close) : "—"}
                          </TableCell>
                          <TableCell
                            className="text-right tabular-nums"
                            title={
                              change === null
                                ? undefined
                                : `收盘 ${Number(r.last_close)}，前收 ${Number(r.previous_close)}。涨跌幅按前一交易收盘价计算`
                            }
                            style={{
                              color: change
                                ? change > 0
                                  ? "var(--market-up)"
                                  : "var(--market-down)"
                                : undefined,
                            }}
                          >
                            {change === null
                              ? "—"
                              : (change > 0 ? "+" : "") +
                                change.toFixed(change !== 0 && Math.abs(change) < 0.005 ? 5 : 2) +
                                "%"}
                          </TableCell>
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
    </div>
  )
}
