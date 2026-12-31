import { useState } from "react"

import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"

export function SessionRecovery({
  username,
  resume,
}: {
  username: string
  resume: (password: string) => Promise<void>
}) {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState("")
  return (
    <Dialog open>
      <DialogContent
        showCloseButton={false}
        onEscapeKeyDown={(event) => event.preventDefault()}
        onPointerDownOutside={(event) => event.preventDefault()}
      >
        <DialogHeader>
          <DialogTitle>登录已过期</DialogTitle>
          <DialogDescription>
            当前页面的输入已保留。请使用原账号重新登录，随后检查并重新提交未完成的操作。
          </DialogDescription>
        </DialogHeader>
        <form
          className="grid gap-4"
          onSubmit={async (event) => {
            event.preventDefault()
            if (pending) return
            const form = event.currentTarget
            const password = String(new FormData(form).get("password"))
            setError("")
            setPending(true)
            try {
              await resume(password)
            } catch (reason) {
              form.reset()
              setError(reason instanceof Error ? reason.message : "登录失败，请重试")
            } finally {
              setPending(false)
            }
          }}
        >
          <Input
            readOnly
            name="username"
            aria-label="原账号"
            value={username}
            autoComplete="username"
          />
          <Input
            required
            type="password"
            aria-label="登录密码"
            placeholder="登录密码"
            name="password"
            autoComplete="current-password"
          />
          {error && (
            <p role="alert" className="text-sm text-destructive">
              {error}
            </p>
          )}
          <Button disabled={pending}>{pending ? "登录中…" : "重新登录"}</Button>
          <Button
            type="button"
            variant="outline"
            disabled={pending}
            onClick={() => {
              if (window.confirm("离开后将丢失尚未保存的输入，确定返回登录页？"))
                window.location.replace("/login")
            }}
          >
            放弃输入并返回登录页
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  )
}
