import { useQuery, useQueryClient } from "@tanstack/react-query"
import { lazy, Suspense, useMemo, useState } from "react"
import { Link, useLocation, useParams } from "react-router-dom"

import { ErrorState, LoadingState } from "@/components/app-shell"
import { DatePicker } from "@/components/date-picker"
import { EquityRiskNote } from "@/components/market-basis-note"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Field, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { ApiError } from "@/lib/api/client"

import {
  getInstrument,
  getInstrumentDailyBars,
  updateInstrumentStatus,
  useIndustries,
} from "../api"
import { aggregateCandles, type CandlePeriod } from "../candles"
import { FinancialReportsPanel } from "../components/financial-reports-panel"
import { FundamentalsPanel } from "../components/fundamentals-panel"
import { industryLevels } from "../industry-levels"
import { BoardTags } from "./board-page"

const CandlestickChart = lazy(() =>
  import("../components/candlestick-chart").then((module) => ({
    default: module.CandlestickChart,
  })),
)

import { useAuthentication } from "@/app/providers"
export function InstrumentDetailPage() {
  const { user } = useAuthentication()
  const readOnly = user?.role !== "admin"
  const { symbol = "" } = useParams()
  const location = useLocation()
  const from: unknown = location.state?.from
  const returnTo =
    typeof from === "string" && from.startsWith("/") && !from.startsWith("//")
      ? from
      : location.pathname.startsWith("/admin/")
        ? "/admin/data?tab=stocks"
        : "/market"
  const isEtf = /^(5|15[89])/.test(symbol)
  const isIndex = /^(sh|sz|bj)\d{6}$/i.test(symbol)
  const [range, setRange] = useState({ start: "", end: "" })
  const [appliedRange, setAppliedRange] = useState(range)
  const [period, setPeriod] = useState<CandlePeriod>("day")
  const [adjustment, setAdjustment] = useState<"raw" | "qfq" | "hfq">("qfq")

  const [statusReason, setStatusReason] = useState("")
  const [statusMessage, setStatusMessage] = useState("")
  const [statusSaving, setStatusSaving] = useState(false)
  const queryClient = useQueryClient()
  const instrument = useQuery({
    queryKey: ["instrument", symbol],
    queryFn: () => getInstrument(symbol),
  })
  const coverage = instrument.data?.price_coverage
  const adjustable = !isIndex && (!isEtf || Boolean(coverage))
  const priceBasis = adjustable ? adjustment : "raw"
  const bars = useQuery({
    enabled: !isEtf || !!instrument.data,
    queryKey: ["instrument-bars", symbol, appliedRange, priceBasis],
    staleTime: (query) => (query.state.data?.notice ? 0 : 30_000),
    queryFn: async () => {
      const load = (mode: typeof adjustment) =>
        getInstrumentDailyBars(symbol, appliedRange.start, appliedRange.end, mode)
      try {
        return { rows: await load(priceBasis), notice: "" }
      } catch (error) {
        if (priceBasis === "raw" || !(error instanceof ApiError) || error.status !== 409)
          throw error
        const day = error.details?.ex_date
        const cause =
          typeof day === "string" && /^\d{4}-\d{2}-\d{2}$/.test(day)
            ? day + " 的股本或分红变动暂时无法准确复权。"
            : "所选时间段的复权资料不完整。"
        return {
          rows: await load("raw"),
          notice: cause + "下图显示不复权价格，除权前后可能出现跳变。",
        }
      }
    },
  })
  const industries = useIndustries(!isIndex && !isEtf)
  const levels = industryLevels(industries.data?.[symbol]).filter((item) => item.name)
  const chartData = useMemo(
    () => aggregateCandles(bars.data?.rows ?? [], period),
    [bars.data, period],
  )
  if (instrument.isLoading) return <LoadingState label="正在加载股票详情" />
  if (instrument.isLoadingError)
    return <ErrorState title="无法加载股票详情" message={instrument.error.message} />
  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 flex-1 basis-64">
          <h1 className="text-2xl font-semibold [overflow-wrap:anywhere]">
            {instrument.data?.symbol} {instrument.data?.name}
            {isEtf && <Badge>ETF</Badge>}
            {isIndex && <Badge variant="secondary">指数 · 不可交易</Badge>}
            {instrument.data?.status === "delisted" && (
              <Badge className="ml-2 align-middle" variant="secondary">
                已退市
              </Badge>
            )}
            {instrument.data?.status === "suspended" && (
              <Badge className="ml-2 align-middle" variant="secondary">
                已停牌
              </Badge>
            )}
          </h1>
          {!isIndex && !isEtf && <BoardTags symbol={symbol} />}
          {!isIndex && !isEtf && industries.error && (
            <p role="alert">
              申万行业暂不可用{" "}
              <Button variant="outline" size="sm" onClick={() => industries.refetch()}>
                重试
              </Button>
            </p>
          )}
          {!isIndex && !isEtf && levels.length > 0 && (
            <ul aria-label="申万行业" className="my-2 flex flex-wrap gap-1 text-sm">
              {levels.map((item) => (
                <li key={item.level}>
                  <Badge
                    variant="link"
                    className="bg-sky-100 text-sky-900 hover:bg-sky-200 hover:text-sky-950 dark:bg-sky-950 dark:text-sky-200 dark:hover:bg-sky-800 dark:hover:text-sky-50"
                    asChild={!!item.code}
                  >
                    {item.code ? (
                      <Link
                        className="hover:underline"
                        to={"/market?industry=" + encodeURIComponent(item.code)}
                      >
                        {item.name}
                      </Link>
                    ) : (
                      item.name
                    )}
                  </Badge>
                </li>
              ))}
            </ul>
          )}
          <p className="text-muted-foreground">
            {instrument.data?.exchange} · 上市日期 {instrument.data?.listed_on ?? "未知"}
          </p>
        </div>
        <Button variant="outline" asChild>
          <Link to={returnTo}>返回来源页面</Link>
        </Button>
      </div>
      {!readOnly && !isIndex && !isEtf && instrument.data?.status !== "delisted" && (
        <Card>
          <CardHeader>
            <CardTitle>交易状态</CardTitle>
            <CardDescription>
              核实交易所公告后可标记停牌；停牌股票不再显示过期与更新按钮，历史 K 线仍保留。
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form
              className="flex flex-col gap-3 sm:flex-row sm:items-end"
              onSubmit={(event) => {
                event.preventDefault()
                setStatusSaving(true)
                setStatusMessage("")
                const nextStatus = instrument.data?.status === "suspended" ? "active" : "suspended"
                void updateInstrumentStatus(symbol, nextStatus, statusReason.trim())
                  .then(() => {
                    setStatusReason("")
                    setStatusMessage(nextStatus === "suspended" ? "已标记停牌" : "已恢复交易状态")
                    return Promise.all([
                      queryClient.invalidateQueries({ queryKey: ["instrument", symbol] }),
                      queryClient.invalidateQueries({ queryKey: ["market"] }),
                      queryClient.invalidateQueries({
                        queryKey: ["admin", "market-data", "coverage"],
                      }),
                    ])
                  })
                  .catch((error: unknown) => {
                    setStatusMessage(error instanceof Error ? error.message : "更新状态失败")
                  })
                  .finally(() => setStatusSaving(false))
              }}
            >
              <Field className="flex-1">
                <FieldLabel htmlFor="status-reason">状态依据</FieldLabel>
                <Input
                  id="status-reason"
                  value={statusReason}
                  onChange={(event) => setStatusReason(event.target.value)}
                  placeholder="例如：交易所停牌公告日期与编号"
                  minLength={4}
                  maxLength={500}
                  required
                />
              </Field>
              <Button type="submit" disabled={statusSaving}>
                {instrument.data?.status === "suspended" ? "恢复交易状态" : "标记停牌"}
              </Button>
            </form>
            {statusMessage && (
              <p className="mt-2 text-sm" aria-live="polite">
                {statusMessage}
              </p>
            )}
          </CardContent>
        </Card>
      )}
      <Card>
        <CardHeader>
          <CardTitle>K 线图</CardTitle>
          <CardDescription>
            红涨绿跌；支持拖动和滚轮缩放。默认加载近十年日线，可通过图例切换
            EXPMA12、SAR、BOLL（20，2）、BBI（3、6、12、24） 和成交量，周/月线由日线聚合。 默认叠加
            MA5（5
            {period === "day" ? "日" : period === "week" ? "周" : "月"}收盘均线），从所选区间的第 5
            根 K 线开始绘制；点击图例可隐藏。
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <Tabs
            value={priceBasis}
            onValueChange={(value) => setAdjustment(value as typeof adjustment)}
          >
            {isIndex && (
              <p className="text-sm text-muted-foreground">
                指数按数据源原始点位展示，不适用基金份额复权。价格指数与全收益指数的分红处理不同，对比时请核对指数口径。
              </p>
            )}
            {isEtf && (
              <div className="rounded-md border border-amber-500/40 bg-amber-500/5 p-3 text-sm leading-6">
                {coverage ? (
                  <p>
                    平台复权数据覆盖 {coverage.start} 至 {coverage.end}，共 {coverage.events}{" "}
                    个价格事件。
                    {coverage.issues > 0 &&
                      `有 ${coverage.issues} 项价格数据不完整，暂时无法查看涉及这些日期的复权行情。`}
                  </p>
                ) : (
                  <p>
                    暂无可用的复权资料，仅显示原价。拆分或分红可能导致价格跳变，请勿直接据此判断亏损。
                  </p>
                )}
                <EquityRiskNote />
              </div>
            )}
            {!isIndex && !isEtf && (
              <div className="text-xs leading-5 text-muted-foreground">
                <EquityRiskNote />
              </div>
            )}
            {adjustable && (
              <TabsList aria-label="价格复权方式">
                {<TabsTrigger value="qfq">前复权</TabsTrigger>}
                <TabsTrigger value="raw">不复权</TabsTrigger>
                {<TabsTrigger value="hfq">后复权</TabsTrigger>}
              </TabsList>
            )}
            <TabsContent value={priceBasis} className="flex flex-col gap-4">
              <p className="text-sm text-muted-foreground" aria-live="polite">
                {bars.data?.notice ? (
                  <strong className="text-amber-800 dark:text-amber-300">{bars.data.notice}</strong>
                ) : priceBasis === "raw" ? (
                  "不复权：展示原始成交价格。"
                ) : (
                  "复权价格用于研究；成交量、成交额保留实际口径，不代表实际账户收益。"
                )}
              </p>
              <ToggleGroup
                type="single"
                value={period}
                onValueChange={(value) => {
                  if (value) setPeriod(value as CandlePeriod)
                }}
                variant="outline"
                aria-label="K 线周期"
              >
                <ToggleGroupItem value="day">日 K</ToggleGroupItem>
                <ToggleGroupItem value="week">周 K</ToggleGroupItem>
                <ToggleGroupItem value="month">月 K</ToggleGroupItem>
              </ToggleGroup>
              <form
                onSubmit={(event) => {
                  event.preventDefault()
                  setAppliedRange(range)
                }}
              >
                <FieldGroup className="sm:grid sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] sm:items-end">
                  <Field>
                    <FieldLabel htmlFor="bar-start">开始日期</FieldLabel>
                    <DatePicker
                      id="bar-start"

                      value={range.start}
                      onValueChange={(dateValue) =>
                        setRange((value) => ({ ...value, start: dateValue }))
                      }
                    />
                  </Field>
                  <Field>
                    <FieldLabel htmlFor="bar-end">结束日期</FieldLabel>
                    <DatePicker
                      id="bar-end"

                      value={range.end}
                      onValueChange={(dateValue) =>
                        setRange((value) => ({ ...value, end: dateValue }))
                      }
                    />
                  </Field>
                  <Button type="submit">查询</Button>
                </FieldGroup>
              </form>
              {bars.isLoading ? (
                <LoadingState label="正在加载日线" />
              ) : bars.isLoadingError ? (
                <div className="flex flex-col items-start gap-3">
                  <ErrorState title="无法加载日线" message={bars.error.message} />
                  <Button
                    variant="outline"
                    disabled={bars.isFetching}
                    onClick={() => void bars.refetch()}
                  >
                    重试日线
                  </Button>
                </div>
              ) : chartData.length ? (
                <Suspense fallback={<LoadingState label="正在加载 K 线图" />}>
                  <CandlestickChart bars={chartData} period={period} />
                </Suspense>
              ) : (
                <p className="text-muted-foreground">所选范围内暂无日线数据。</p>
              )}
            </TabsContent>
          </Tabs>
        </CardContent>
      </Card>
      {!isIndex && !isEtf && (
        <>
          <FinancialReportsPanel key={`${symbol}-reports`} symbol={symbol} />
          <FinancialReportsPanel key={`${symbol}-business`} symbol={symbol} business />
          <FundamentalsPanel key={symbol} symbol={symbol} />
        </>
      )}
    </div>
  )
}
