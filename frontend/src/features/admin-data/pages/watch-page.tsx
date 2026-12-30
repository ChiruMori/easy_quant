import { useMutation, useQuery } from "@tanstack/react-query"
import { useState } from "react"
import { Link, Navigate } from "react-router-dom"

import { useAuthentication } from "@/app/providers"
import { CodeWorkspace } from "@/components/code-workspace"
import { ConfirmAction } from "@/components/confirm-action"
import { PageHeader } from "@/components/page-header"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { apiRequest } from "@/lib/api/client"

const empty = {
  id: "",
  name: "",
  description: "",
  tags: "",
  show: true,
  days: 1,
  rule: "def observe(code):\n    return RSI, RSI > 80",
  example: "",
}
type Config = typeof empty
type Item = Config & {
  enabled: boolean
  count: number | null
  day: string | null
  pending: boolean
}
const url = "/market-data/watches"

export function WatchPage({ manage = false }: { manage?: boolean }) {
  const { user } = useAuthentication()
  const admin = user?.role === "admin"
  const [search, filter] = useState("")
  const [draft, edit] = useState<Config | null>(null)
  const [code, setCode] = useState("000001")
  const [tested, test] = useState(false)
  const [message, report] = useState("")
  const q = useQuery({
    queryKey: ["watches", user?.role],
    queryFn: () => apiRequest<{ items: Item[]; fields: string[] }>(url),
  })
  const mutation = useMutation({
    mutationFn: (data: { action: string; id?: string; code?: string }) =>
      apiRequest<{ selected: boolean; value: number; day: string }>(url, {
        method: "POST",
        body: JSON.stringify(data),
      }),
    onSuccess: (result, data) => {
      if (data.action === "test") {
        test(true)
        report(
          result.day + " · 指标值 " + result.value + (result.selected ? " · 入选" : " · 未入选"),
        )
        return
      }
      edit(null)
      test(false)
      report(
        data.action === "run"
          ? "任务已提交，完成后刷新查看"
          : data.action === "save"
            ? unchanged
              ? "已保存，发布状态和观测结果保持不变。"
              : "已保存，请启用。数据在下次执行后更新。"
            : "操作成功",
      )
      void q.refetch()
    },
    onError: (error) => report(error.message),
  })
  function start(c: Config | null) {
    edit(c)
    test(false)
    report("")
    window.scrollTo(0, 0)
  }
  function change(c: Partial<Config>) {
    if (draft) edit({ ...draft, ...c })
    if (c.rule !== undefined) test(false)
    report("")
  }
  const unchanged =
    !!draft?.id && q.data?.items.find((item) => item.id === draft.id)?.rule === draft.rule
  if (manage && !admin) return <Navigate to="/watches" replace />
  const items = q.data?.items.filter(
    (c) =>
      (manage || c.enabled) &&
      [c.name, c.description, c.tags].join(" ").toLowerCase().includes(search.trim().toLowerCase()),
  )
  return (
    <div className="min-w-0 space-y-4">
      <PageHeader
        title={manage ? "观测管理" : "指标观测"}
        description="按最近一次成功运行的行情日展示，停牌或数据不足可能影响入选数量。"
        actions={
          <div className="flex gap-2">
            {admin && (
              <Button asChild variant="outline">
                <Link to={manage ? "/watches" : "/admin/watches"}>
                  {manage ? "返回观测" : "管理观测"}
                </Link>
              </Button>
            )}
            {manage && !draft && <Button onClick={() => start(empty)}>新建观测</Button>}
          </div>
        }
      />
      {q.error && <Button onClick={() => q.refetch()}>加载失败，点击重试</Button>}
      {q.isLoading && <p role="status">正在加载…</p>}
      {message && (
        <p role="status" className="rounded-md bg-muted p-3 break-words">
          {message}
        </p>
      )}
      <fieldset disabled={mutation.isPending} className="min-w-0 space-y-4">
        {draft ? (
          <Card className="gap-4 p-5">
            {unchanged ? (
              <p>规则未变，保存后保留当前发布状态和结果。</p>
            ) : (
              <strong className="text-amber-700">保存后需重新启用，数据将在下次运行后更新。</strong>
            )}
            <label htmlFor="观测名称">
              观测名称
              <Input
                id="观测名称"
                maxLength={30}
                value={draft.name}
                onChange={(e) => change({ name: e.target.value })}
              />
            </label>
            <label htmlFor="标签（逗号分隔）">
              标签（逗号分隔）
              <Input
                id="标签（逗号分隔）"
                value={draft.tags}
                onChange={(e) => change({ tags: e.target.value })}
              />
            </label>
            <label htmlFor="历史保留天数">
              历史保留天数
              <Input
                id="历史保留天数"
                type="number"
                min={1}
                max={3650}
                value={draft.days}
                onChange={(e) => change({ days: Number(e.target.value) })}
              />
            </label>
            <label>
              <input
                type="checkbox"
                checked={draft.show}
                onChange={(e) => change({ show: e.target.checked })}
              />{" "}
              展示指标值
            </label>
            {(["description", "rule", "example"] as const).map((k, i) =>
              k === "rule" ? (
                <section key={k} className="min-w-0 space-y-2">
                  <h2>观测规则</h2>
                  <CodeWorkspace
                    readOnly={false}
                    value={draft.rule}
                    onChange={(rule) => change({ rule })}
                  />
                </section>
              ) : (
                <label key={k}>
                  {["观测描述", "观测规则", "策略示例（仅展示）"][i]}
                  <textarea
                    className="block w-full rounded-md border bg-background p-3 font-mono text-sm"
                    rows={4}
                    maxLength={3000}
                    value={draft[k]}
                    onChange={(e) => change({ [k]: e.target.value })}
                  />
                </label>
              ),
            )}
            <p className="text-sm text-muted-foreground">
              可在 observe(code) 内调用 context.factor 或
              context.library，返回数值与布尔值。也可按模板返回字段和比较条件，多条件用 and
              连接。可用字段 {q.data?.fields.join("、")}
            </p>
            <label htmlFor="测试代码">
              测试代码
              <Input
                id="测试代码"
                value={code}
                onChange={(e) => {
                  setCode(e.target.value)
                  test(false)
                }}
              />
            </label>
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => mutation.mutate({ ...draft, action: "test", code })}>
                快速测试
              </Button>
              <Button
                disabled={(!tested && !unchanged) || !draft.name.trim()}
                onClick={() => mutation.mutate({ ...draft, action: "save", code })}
              >
                保存
              </Button>
              <Button variant="outline" onClick={() => start(null)}>
                取消
              </Button>
            </div>
            {message && <p>{message}</p>}
          </Card>
        ) : (
          <>
            <Input
              placeholder="搜索名称、描述或标签"
              value={search}
              onChange={(e) => filter(e.target.value)}
            />
            {items?.length === 0 && <p>无匹配观测</p>}
            <div className="grid gap-3 lg:grid-cols-2">
              {items?.map((c) => (
                <Card key={c.id} className="min-w-0 gap-3 p-5">
                  <div className="flex flex-wrap items-center justify-between gap-2 font-semibold">
                    {c.enabled ? (
                      <Link
                        className="break-all text-primary hover:underline"
                        to={"/watches/" + c.id}
                      >
                        {c.name}
                      </Link>
                    ) : (
                      c.name
                    )}
                    <span className="text-sm">
                      {!c.enabled ? "待发布" : c.day ? c.day + " · " + c.count + " 只" : "等待执行"}
                    </span>
                  </div>
                  <p className="text-sm break-words text-muted-foreground">{c.description}</p>
                  <div className="flex flex-wrap gap-2">
                    {Array.from(new Set(c.tags.split(/[,，]/).filter(Boolean))).map((t) => (
                      <Badge variant="secondary" key={t}>
                        {t}
                      </Badge>
                    ))}
                    {c.pending && c.day && <Badge>等待更新</Badge>}
                  </div>
                  {manage && (
                    <div className="flex flex-wrap gap-2">
                      <Button size="sm" onClick={() => start(c)}>
                        编辑
                      </Button>
                      {Object.entries({
                        toggle: c.enabled ? "停用" : "启用",
                        run: "重跑",
                      }).map(([action, label]) => (
                        <Button
                          key={action}
                          size="sm"
                          variant="outline"
                          disabled={action === "run" && !c.enabled}
                          onClick={() => {
                            mutation.mutate({ action, id: c.id })
                          }}
                        >
                          {label}
                        </Button>
                      ))}
                      <ConfirmAction
                        label="删除"
                        title={"永久删除「" + c.name + "」？"}
                        description="将同时删除该观测的配置和全部历史入选结果。此操作无法撤销，请确认已不再需要这些数据。"
                        action={() => mutation.mutateAsync({ action: "delete", id: c.id })}
                      />
                    </div>
                  )}
                </Card>
              ))}
            </div>
          </>
        )}
      </fieldset>
    </div>
  )
}
