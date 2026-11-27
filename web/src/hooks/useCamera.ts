import { useState, useCallback } from 'react'
import { api } from '../api/client'

interface CameraState {
  connecting: boolean
  disconnecting: boolean
  error: string | null
}

interface UseCameraResult extends CameraState {
  connect: (url: string, width?: number, height?: number, fps?: number) => Promise<void>
  disconnect: () => Promise<void>
  pauseInference: () => Promise<void>
  resumeInference: () => Promise<void>
  confirmFraming: () => Promise<void>
  clearFraming: () => Promise<void>
  clearError: () => void
}

export function useCamera(): UseCameraResult {
  const [state, setState] = useState<CameraState>({
    connecting: false,
    disconnecting: false,
    error: null,
  })

  const connect = useCallback(async (
    url: string,
    width = 1280,
    height = 720,
    fps = 15,
  ) => {
    setState(s => ({ ...s, connecting: true, error: null }))
    try {
      await api.cameraConnect({ url, width, height, fps })
    } catch (err) {
      setState(s => ({ ...s, error: String((err as Error).message ?? err) }))
    } finally {
      setState(s => ({ ...s, connecting: false }))
    }
  }, [])

  const disconnect = useCallback(async () => {
    setState(s => ({ ...s, disconnecting: true, error: null }))
    try {
      await api.cameraDisconnect()
    } catch (err) {
      setState(s => ({ ...s, error: String((err as Error).message ?? err) }))
    } finally {
      setState(s => ({ ...s, disconnecting: false }))
    }
  }, [])

  const simplePost = useCallback((fn: () => Promise<unknown>) => async () => {
    try {
      await fn()
    } catch (err) {
      setState(s => ({ ...s, error: String((err as Error).message ?? err) }))
    }
  }, [])

  return {
    ...state,
    connect,
    disconnect,
    pauseInference:  simplePost(api.inferencePause),
    resumeInference: simplePost(api.inferenceResume),
    confirmFraming:  simplePost(api.confirmFraming),
    clearFraming:    simplePost(api.clearFraming),
    clearError: () => setState(s => ({ ...s, error: null })),
  }
}
