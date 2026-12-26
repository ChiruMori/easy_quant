import { useQuery } from "@tanstack/react-query"
import { Link } from "react-router-dom"

import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"

import { listIndices } from "../api"
export function IndicesPanel() {
  const catalog = useQuery({ queryKey: ["admin", "indices"], queryFn: listIndices })
  if (catalog.error) return <p role="alert">指数目录加载失败</p>
  if (!catalog.data) return <p>正在读取…</p>
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>指数</TableHead>
          <TableHead>最新交易日</TableHead>
          <TableHead>自动同步状态</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {catalog.data.items.map((row) => (
          <TableRow key={row.symbol}>
            <TableCell>
              <Link to={"/admin/data/instruments/" + row.symbol}>
                {row.symbol} {row.name}
              </Link>
            </TableCell>
            <TableCell>{row.last_trading_day ?? "—"}</TableCell>
            <TableCell>{row.sync_status}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}
