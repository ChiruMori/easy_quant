import { useQuery, useQueryClient } from "@tanstack/react-query"
import { Plus } from "lucide-react"
import { useState } from "react"

import { ErrorState, LoadingState } from "@/components/app-shell"
import { IconButton } from "@/components/icon-button"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"

import { createInvitation, listInvitations } from "../api"

export function InvitationsPage() {
  const client = useQueryClient()
  const query = useQuery({ queryKey: ["admin", "invitations"], queryFn: listInvitations })
  const [token, setToken] = useState("")
  const [error, setError] = useState("")
  if (query.isLoading) return <LoadingState label="正在加载邀请码" />
  if (query.isLoadingError)
    return <ErrorState title="无法加载邀请码" message={query.error.message} />
  return (
    <div className="flex flex-col gap-5">
      {error && <ErrorState title="无法签发邀请码" message={error} />}
      <Card className="max-w-2xl">
        <CardHeader>
          <CardTitle>签发邀请码</CardTitle>
          <CardDescription>邀请码有效期 7 天、只能使用一次，明文仅在签发时展示。</CardDescription>
        </CardHeader>
        <CardContent>
          {token ? (
            <Alert>
              <AlertTitle>请立即复制邀请码</AlertTitle>
              <AlertDescription className="font-mono break-all">{token}</AlertDescription>
            </Alert>
          ) : (
            <p className="text-sm text-muted-foreground">尚未签发新邀请码。</p>
          )}
        </CardContent>
        <CardFooter>
          <IconButton
            icon={Plus}
            label="签发邀请码"
            onClick={async () => {
              setError("")
              try {
                const invitation = await createInvitation()
                setToken(invitation.token)
                await client.invalidateQueries({ queryKey: ["admin", "invitations"] })
              } catch (reason) {
                setError(reason instanceof Error ? reason.message : "签发失败，请重试")
              }
            }}
          />
        </CardFooter>
      </Card>
      <div>
        <h2 className="text-lg font-semibold">签发记录</h2>
        <ul className="mt-3 flex flex-col gap-2">
          {query.data?.map((item) => (
            <li
              className="flex flex-wrap items-center justify-between gap-3 rounded-md border p-3"
              key={item.id}
            >
              <span className="min-w-0 flex-1 basis-64 [overflow-wrap:anywhere]">
                {item.id} · 有效期至 {new Date(item.expires_at).toLocaleString()}
              </span>
              <Badge variant="secondary">{item.used_at ? "已使用" : "未使用"}</Badge>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
