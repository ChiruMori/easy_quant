import { useState } from "react"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"

export function MarketPagination({
  page,
  pageSize,
  total,
  busy,
  onPage,
}: {
  page: number
  pageSize: number
  total: number
  busy: boolean
  onPage: (target: number, direction: "next" | "previous" | "jump") => void
}) {
  const [input, setInput] = useState(String(page))
  const [error, setError] = useState("")
  const last = Math.ceil(total / pageSize)
  return (
    <div className="flex flex-col gap-3 border-t pt-4 lg:flex-row lg:items-center lg:justify-between">
      <p className="text-sm text-muted-foreground">
        第 {page} / {last} 页，共 {total.toLocaleString("zh-CN")} 条
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <Button
          variant="outline"
          disabled={page <= 1 || busy}
          onClick={() => onPage(page - 1, "previous")}
        >
          上一页
        </Button>
        <Button
          variant="outline"
          disabled={page >= last || busy}
          onClick={() => onPage(page + 1, "next")}
        >
          下一页
        </Button>
        <form
          className="flex flex-wrap items-center gap-2"
          onSubmit={(event) => {
            event.preventDefault()
            const target = Number(input)
            if (!Number.isSafeInteger(target) || target < 1 || target > last) {
              setError(`请输入 1 到 ${last} 之间的页码`)
              return
            }
            setError("")
            onPage(target, "jump")
          }}
        >
          <Input
            className="w-24"
            inputMode="numeric"
            pattern="[0-9]*"
            aria-label="页码"
            value={input}
            onChange={(event) => setInput(event.target.value)}
          />
          <Button type="submit" disabled={busy}>
            跳转
          </Button>
        </form>
        {error && <p role="alert">{error}</p>}
      </div>
    </div>
  )
}
