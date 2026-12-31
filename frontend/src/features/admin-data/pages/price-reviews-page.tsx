import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { Link } from "react-router-dom"

import { PageHeader } from "@/components/page-header"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { apiRequest } from "@/lib/api/client"

const endpoint = "/admin/market-data/price-reviews"
const statuses = { pending: "待核验", stale: "资料变化，需复核", verified: "已核验" }
const methods = { unchanged: "不调整价格", reference: "按除权参考价调整", reopen: "撤销核验" }
type Item = {
  symbol: string
  name: string
  revision: string
  status: keyof typeof statuses
  issue: { ex_date: string; reason: string; categories: number[] }
  previous_day: string
  previous_close: string | null
  history: {
    method: keyof typeof methods
    available_at: string
    evidence: string
    notice_date: string | null
    reference_price: string | null
    previous_close: string
  }[]
}

function ReviewForm({ item, close }: { item: Item; close: () => void }) {
  const client = useQueryClient()
  const [method, setMethod] = useState("")
  const save = useMutation({
    mutationFn: (data: FormData) =>
      apiRequest(endpoint, {
        method: "POST",
        body: JSON.stringify({
          ...Object.fromEntries(data),
          method,
          symbol: item.symbol,
          revision: item.revision,
          ex_date: item.issue.ex_date,
        }),
      }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["price-reviews"] })
      void client.invalidateQueries({ queryKey: ["instrument-bars", item.symbol] })
      close()
    },
  })
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !save.isPending) close()
      }}
    >
      <DialogContent className="max-h-[90dvh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>
            {item.symbol} {item.name} · {item.issue.ex_date}
          </DialogTitle>
          <DialogDescription>
            核对当日全部事件。结论仅用于当前行情图，不改变回测或持仓权益。
          </DialogDescription>
        </DialogHeader>
        <p className="text-sm">
          {item.issue.reason} ·{" "}
          {item.previous_close
            ? item.previous_day + " 前收盘 " + item.previous_close + " 元"
            : "缺少原始前收盘价，暂不能确认"}
        </p>
        <form
          className="grid gap-4 text-sm"
          onSubmit={(e) => {
            e.preventDefault()
            save.mutate(new FormData(e.currentTarget))
          }}
        >
          <fieldset className="grid gap-2">
            <legend className="mb-2 font-medium">核验结论</legend>
            {Object.entries(methods).map(([key, label]) =>
              key === "reopen" && item.status === "pending" ? null : (
                <label key={key} className="flex items-center gap-2">
                  <input
                    type="radio"
                    name="method"
                    value={key}
                    required
                    disabled={!item.previous_close && key !== "reopen"}
                    onChange={() => setMethod(key)}
                  />
                  {label}
                </label>
              ),
            )}
          </fieldset>
          {method === "reference" && (
            <label htmlFor="reference_price">
              公告除权参考价（元）
              <Input required id="reference_price" name="reference_price" inputMode="decimal" />
              <span className="text-muted-foreground">
                请按公告核对生效日和适用条件，勿填实际开盘价、收盘价或复权比例。
              </span>
            </label>
          )}
          {method !== "reopen" && (
            <label htmlFor="notice_date">
              公告日期
              <Input required id="notice_date" name="notice_date" type="date" />
            </label>
          )}
          <label htmlFor="evidence">
            {method === "reopen" ? "撤销理由" : "公告标题、编号及核验依据"}
            <Input required minLength={4} maxLength={300} id="evidence" name="evidence" />
          </label>
          {save.error && (
            <p role="alert" className="text-destructive">
              {save.error.message}
            </p>
          )}
          <Button disabled={!method || save.isPending} type="submit">
            {save.isPending ? "保存中…" : "确认保存"}
          </Button>
        </form>
        {item.history.map((r, i) => (
          <div key={i} className="border-t pt-2 text-sm break-all">
            <strong>{methods[r.method]}</strong> · {new Date(r.available_at).toLocaleString()}
            {r.notice_date && (
              <p>
                公告 {r.notice_date} · 前收 {r.previous_close} → 参考价 {r.reference_price}
              </p>
            )}
            <p>{r.evidence}</p>
          </div>
        ))}
      </DialogContent>
    </Dialog>
  )
}

export function PriceReviewsPage() {
  const [search, setSearch] = useState("")
  const [filter, setFilter] = useState("pending")
  const [selected, select] = useState<Item | null>(null)
  const query = useQuery({
    queryKey: ["price-reviews"],
    queryFn: () => apiRequest<Item[]>(endpoint),
  })
  const all = query.data ?? []
  const done = all.filter((i) => i.status === "verified").length
  const items = all.filter(
    (i) =>
      (filter === "all" || (filter === "verified") === (i.status === "verified")) &&
      [i.symbol, i.name, i.issue.ex_date].some((v) => v.includes(search.trim())),
  )
  return (
    <main className="grid min-w-0 gap-5">
      <PageHeader
        title="特殊复权核验"
        description="按生效日列出自动处理后仍缺少价格结论的事件。以交易所或公司公告为准，资料不足时保留待核验。"
        actions={
          <Button
            variant="outline"
            onClick={() => void query.refetch()}
            disabled={query.isFetching}
          >
            刷新
          </Button>
        }
      />
      <div className="flex flex-wrap gap-2">
        <Select value={filter} onValueChange={setFilter}>
          <SelectTrigger aria-label="核验状态" className="w-36">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="pending">待处理 {all.length - done}</SelectItem>
            <SelectItem value="verified">已核验 {done}</SelectItem>
            <SelectItem value="all">全部 {all.length}</SelectItem>
          </SelectContent>
        </Select>
        <Input
          className="max-w-xs"
          aria-label="搜索事件"
          placeholder="股票代码、名称或生效年月"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>
      {query.error && <p role="alert">无法更新核验清单，请刷新重试。</p>}
      {query.isPending ? (
        <p>正在读取复权事件…</p>
      ) : (
        !query.error && !items.length && <p>没有符合条件的事件。</p>
      )}
      <ul className="divide-y rounded-lg border bg-card">
        {items.map((i) => (
          <li key={i.revision} className="flex flex-wrap items-center gap-3 p-4 text-sm">
            <time>{i.issue.ex_date}</time>
            <Link
              className="w-36 font-medium text-primary hover:underline"
              to={"/instruments/" + i.symbol}
            >
              {i.symbol} {i.name}
            </Link>
            <div className="min-w-40 flex-1">
              <p>{i.issue.reason}</p>
              <span className="text-muted-foreground">
                {i.previous_close
                  ? i.previous_day + " 前收 " + i.previous_close + " 元"
                  : "缺少前收盘价"}
              </span>
            </div>
            <Badge variant={i.status === "verified" ? "success" : "warning"}>
              {statuses[i.status]}
            </Badge>
            <Button size="sm" variant="outline" onClick={() => select(i)}>
              {i.status === "verified" ? "查看与更正" : "核验"}
            </Button>
          </li>
        ))}
      </ul>
      {selected && <ReviewForm item={selected} close={() => select(null)} />}
    </main>
  )
}
