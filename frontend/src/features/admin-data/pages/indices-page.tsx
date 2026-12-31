import { useQuery } from "@tanstack/react-query"
import { useState } from "react"
import { Link } from "react-router-dom"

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

import { listIndices } from "../api"
import { MarketPagination } from "../components/market-pagination"
export function IndicesPanel({ etf = false }: { etf?: boolean }) {
  const label = etf ? "ETF" : "指数"
  const [page, setPage] = useState(1)
  const [search, setSearch] = useState("")
  const catalog = useQuery({
    queryKey: ["admin", "indices", etf, page, search],
    queryFn: () => listIndices(page, search, etf),
  })
  if (catalog.isLoadingError) return <p role="alert">{label}目录加载失败</p>
  if (!catalog.data) return <p>正在读取…</p>
  return (
    <div className="space-y-3">
      {catalog.data.total !== undefined && (
        <form
          className="flex gap-2"
          onSubmit={(event) => {
            event.preventDefault()
            setPage(1)
            setSearch(String(new FormData(event.currentTarget).get("keyword") ?? "").trim())
          }}
        >
          <Input
            name="keyword"
            aria-label={label + "代码或名称"}
            placeholder={label + "代码或名称"}
            defaultValue={search}
          />
          <Button type="submit">搜索</Button>
        </form>
      )}
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{label}</TableHead>
            <TableHead>最新交易日</TableHead>
            <TableHead>自动同步状态</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {catalog.data.items.map((row) => (
            <TableRow key={row.symbol}>
              <TableCell>
                <Link
                  className="font-medium text-blue-600 underline-offset-4 hover:underline dark:text-blue-400"
                  state={{ from: "/admin/data?tab=" + (etf ? "etfs" : "indices") }}
                  to={"/admin/data/instruments/" + row.symbol}
                >
                  {row.symbol} {row.name}
                </Link>
              </TableCell>
              <TableCell>{row.last_trading_day ?? "—"}</TableCell>
              <TableCell>{row.sync_status}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      {!catalog.data.items.length && <p>没有匹配的{label}</p>}
      {!!catalog.data.total && (
        <MarketPagination
          key={page}
          page={page}
          pageSize={catalog.data.page_size ?? 50}
          total={catalog.data.total}
          busy={catalog.isFetching}
          onPage={(target) => setPage(target)}
        />
      )}
    </div>
  )
}
