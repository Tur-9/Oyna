import { createContext, useContext, useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { api, ApiError } from '../../shared/api'

export type Role = 'PLAYER' | 'OWNER' | 'ORGANIZER' | 'ADMIN'
export type User = {
  id: string
  email: string
  display_name: string
  role: Role
  owner_status: 'PENDING' | 'APPROVED' | 'REJECTED' | 'REVISION_REQUIRED' | null
  organizer_status: 'PENDING' | 'APPROVED' | 'REJECTED' | 'REVISION_REQUIRED' | null
  can_book: boolean
  /** False for an organizer or admin: no booking, matches or teams. */
  can_play: boolean
  /** Set when an account that can no longer book still has earlier records. */
  has_history: boolean
  avatar_url: string
}
/** Accounts that use the player features. An owner plays like anyone else away from their own venue. */
export const isPlayerRole = (role: Role | undefined) => role === 'PLAYER' || role === 'OWNER'
export const roleLabels: Record<Role, string> = {
  PLAYER: 'Player', OWNER: 'Owner', ORGANIZER: 'Organizer', ADMIN: 'Admin',
}

type SessionState =
  | { status: 'loading' | 'anonymous' }
  | { status: 'error'; message: string }
  | { status: 'authenticated'; user: User }

const SessionContext = createContext<{
  session: SessionState
  setUser: (user: User | null) => void
  retry: () => void
} | null>(null)

export function SessionProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<SessionState>({ status: 'loading' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    api<User>('/auth/me/', { signal: controller.signal }).then(
      (user) => setSession({ status: 'authenticated', user }),
      (error: ApiError) => {
        if (controller.signal.aborted) return
        setSession(error.status === 401
          ? { status: 'anonymous' }
          : { status: 'error', message: error.message })
      },
    )
    return () => controller.abort()
  }, [attempt])

  function setUser(user: User | null) {
    setSession(user ? { status: 'authenticated', user } : { status: 'anonymous' })
  }

  function retry() {
    setSession({ status: 'loading' })
    setAttempt((number) => number + 1)
  }

  return <SessionContext.Provider value={{ session, setUser, retry }}>{children}</SessionContext.Provider>
}

export function useSession() {
  const context = useContext(SessionContext)
  if (!context) throw new Error('Session provider is missing')
  return context
}
