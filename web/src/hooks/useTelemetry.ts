import { useEffect, useState, useRef, useCallback } from 'react'
import { api } from '../api/client'
import type { TelemetryInfo } from '../types'

const POLL_INTERVAL_MS = 2000

export function useTelemetry() {
  const [telemetry, setTelemetry] = useState<TelemetryInfo | null>(null)
  const mountedRef = useRef(true)

  const fetch = useCallback(async () => {
    try {
      const data = await api.telemetry()
      if (mountedRef.current) setTelemetry(data)
    } catch (_) {}
  }, [])

  useEffect(() => {
    mountedRef.current = true
    fetch()
    const id = setInterval(fetch, POLL_INTERVAL_MS)
    return () => {
      mountedRef.current = false
      clearInterval(id)
    }
  }, [fetch])

  return telemetry
}
