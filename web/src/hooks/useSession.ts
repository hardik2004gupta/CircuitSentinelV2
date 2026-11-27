import { useState, useCallback } from 'react'
import { api } from '../api/client'
import type { SessionInfo, Disposition } from '../types'

interface UseSessionResult {
  busy: boolean
  error: string | null
  start: (boardLabel: string, zoneId: string) => Promise<SessionInfo | null>
  pause: (id: string) => Promise<void>
  resume: (id: string) => Promise<void>
  finish: (id: string) => Promise<void>
  updateDisposition: (id: string, disposition: Disposition, notes?: string) => Promise<void>
  saveEvidence: (zoneId?: string) => Promise<string | null>
  clearError: () => void
}

export function useSession(): UseSessionResult {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const wrap = useCallback(async <T>(fn: () => Promise<T>): Promise<T | null> => {
    setBusy(true)
    setError(null)
    try {
      return await fn()
    } catch (err) {
      setError(String((err as Error).message ?? err))
      return null
    } finally {
      setBusy(false)
    }
  }, [])

  const start = useCallback((boardLabel: string, zoneId: string) =>
    wrap(() => api.startSession({ board_label: boardLabel, zone_id: zoneId })) as Promise<SessionInfo | null>,
    [wrap])

  const pause  = useCallback((id: string) => wrap(() => api.pauseSession(id)).then(() => {}), [wrap])
  const resume = useCallback((id: string) => wrap(() => api.resumeSession(id)).then(() => {}), [wrap])
  const finish = useCallback((id: string) => wrap(() => api.finishSession(id)).then(() => {}), [wrap])

  const updateDisposition = useCallback(
    (id: string, disposition: Disposition, notes?: string) =>
      wrap(() => api.updateDisposition(id, disposition, notes)).then(() => {}),
    [wrap])

  const saveEvidence = useCallback(async (zoneId = 'ZONE-A'): Promise<string | null> => {
    const res = await wrap(() => api.saveEvidence(zoneId))
    return res?.evidence_id ?? null
  }, [wrap])

  return {
    busy,
    error,
    start,
    pause,
    resume,
    finish,
    updateDisposition,
    saveEvidence,
    clearError: () => setError(null),
  }
}
