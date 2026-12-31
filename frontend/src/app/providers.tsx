import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import {
  createContext,
  type PropsWithChildren,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react"

import { RequestLoading } from "@/components/request-loading"
import { Button } from "@/components/ui/button"
import { TooltipProvider } from "@/components/ui/tooltip"
import { apiRequest, setCsrfToken } from "@/lib/api/client"
import type { CurrentSession, CurrentUser } from "@/lib/api/types"

import { SessionRecovery } from "./session-recovery"

interface AuthenticationState {
  user: CurrentUser | null
  loading: boolean
  refresh: () => Promise<void>
  login: (username: string, password: string) => Promise<void>
  logout: () => Promise<void>
}

const AuthenticationContext = createContext<AuthenticationState | null>(null)
const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: false, staleTime: 30_000 } },
})

function AuthenticationProvider({ children }: PropsWithChildren) {
  const [user, setUser] = useState<CurrentUser | null>(null)
  const [expired, setExpired] = useState(false)
  const [stale, setStale] = useState(false)
  useEffect(() => {
    if (!user) return
    function expire() {
      setExpired(true)
    }
    window.addEventListener("session-expired", expire)
    const cache = queryClient.getQueryCache()
    const unsubscribe = cache.subscribe((event) => {
      if (event.type === "updated" || event.type === "observerRemoved") {
        setStale(
          cache
            .getAll()
            .some((q) => q.isActive() && q.state.status === "error" && q.state.data !== undefined),
        )
      }
    })
    return () => {
      window.removeEventListener("session-expired", expire)
      unsubscribe()
    }
  }, [user])
  const [loading, setLoading] = useState(true)
  const refresh = useCallback(async () => {
    const current = await apiRequest<CurrentSession>("/auth/me")
    setUser(current.user)
    setCsrfToken(current.csrf_token)
  }, [])
  useEffect(() => {
    void refresh()
      .catch(() => {
        setUser(null)
        setCsrfToken(undefined)
      })
      .finally(() => setLoading(false))
  }, [refresh])
  const login = useCallback(async (username: string, password: string) => {
    const current = await apiRequest<CurrentSession>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    })
    setUser(current.user)
    setCsrfToken(current.csrf_token)
  }, [])
  const logout = useCallback(async () => {
    await apiRequest<void>("/auth/logout", { method: "POST" })
    setUser(null)
    setExpired(false)
    setStale(false)
    setCsrfToken(undefined)
    queryClient.clear()
  }, [])
  const value = useMemo(
    () => ({ user, loading, refresh, login, logout }),
    [user, loading, refresh, login, logout],
  )
  return (
    <AuthenticationContext.Provider value={value}>
      {children}
      {user && expired && (
        <SessionRecovery
          username={user.username}
          resume={async (password) => {
            const current = await apiRequest<CurrentSession>("/auth/login", {
              method: "POST",
              body: JSON.stringify({ username: user.username, password }),
            })
            if (current.user.id !== user.id) {
              queryClient.clear()
              window.location.replace("/")
              return
            }
            setCsrfToken(current.csrf_token)
            setUser(current.user)
            setExpired(false)
            void queryClient.refetchQueries({
              type: "active",
              predicate: (q) => q.state.status === "error",
            })
          }}
        />
      )}
      {user && !expired && stale && (
        <div
          role="alert"
          className="fixed inset-x-3 bottom-3 z-50 mx-auto flex max-w-lg items-center justify-between gap-3 rounded-lg border bg-background p-3 text-sm shadow-lg"
        >
          部分数据未能刷新，仍显示上次加载的内容。
          <Button
            size="sm"
            variant="outline"
            onClick={() =>
              void queryClient.refetchQueries({
                type: "active",
                predicate: (q) => q.state.status === "error",
              })
            }
          >
            重试刷新
          </Button>
        </div>
      )}
    </AuthenticationContext.Provider>
  )
}

export function useAuthentication() {
  const value = useContext(AuthenticationContext)
  if (!value) throw new Error("useAuthentication 必须在 AppProviders 内使用")
  return value
}

export function AppProviders({ children }: PropsWithChildren) {
  return (
    <QueryClientProvider client={queryClient}>
      <TooltipProvider>
        <AuthenticationProvider>
          {children}
          <RequestLoading />
        </AuthenticationProvider>
      </TooltipProvider>
    </QueryClientProvider>
  )
}
