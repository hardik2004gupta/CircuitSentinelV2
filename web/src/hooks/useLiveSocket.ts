import { useEffect, useRef, useState, useCallback } from 'react'
import { WS_URL } from '../api/client'
import type { LiveState } from '../types'

type SocketStatus = 'connecting' | 'connected' | 'disconnected'

interface UseLiveSocketResult {
  liveState: LiveState | null
  socketStatus: SocketStatus
}

const RECONNECT_DELAY_MS = 2000
const MAX_RECONNECT_DELAY_MS = 30000

export function useLiveSocket(): UseLiveSocketResult {
  const [liveState, setLiveState] = useState<LiveState | null>(null)
  const [socketStatus, setSocketStatus] = useState<SocketStatus>('disconnected')

  const wsRef = useRef<WebSocket | null>(null)
  const delayRef = useRef(RECONNECT_DELAY_MS)
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const mountedRef = useRef(true)

  const connect = useCallback(() => {
    if (!mountedRef.current) return

    setSocketStatus('connecting')

    // In production (served from backend on port 8000), derive WS URL from origin.
    // In dev (Vite on port 5173), Vite proxy can't forward WS upgrades, so connect
    // directly to the backend. D-033.
    const wsProto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const isDev = window.location.port === '5173'
    const origin = isDev ? 'ws://127.0.0.1:8000' : `${wsProto}//${window.location.host}`
    const url = origin + WS_URL

    const ws = new WebSocket(url)
    wsRef.current = ws

    ws.onopen = () => {
      if (!mountedRef.current) { ws.close(); return }
      setSocketStatus('connected')
      delayRef.current = RECONNECT_DELAY_MS
    }

    ws.onmessage = (event) => {
      if (!mountedRef.current) return
      try {
        const data = JSON.parse(event.data) as LiveState
        setLiveState(data)
      } catch (_) {}
    }

    ws.onerror = () => {}

    ws.onclose = () => {
      if (!mountedRef.current) return
      setSocketStatus('disconnected')
      wsRef.current = null
      timerRef.current = setTimeout(() => {
        if (mountedRef.current) connect()
      }, delayRef.current)
      delayRef.current = Math.min(delayRef.current * 2, MAX_RECONNECT_DELAY_MS)
    }
  }, [])

  useEffect(() => {
    mountedRef.current = true
    connect()
    return () => {
      mountedRef.current = false
      if (timerRef.current) clearTimeout(timerRef.current)
      if (wsRef.current) wsRef.current.close()
    }
  }, [connect])

  return { liveState, socketStatus }
}
