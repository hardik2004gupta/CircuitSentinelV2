import type {
  EvidenceInfo,
  HealthInfo,
  LiveState,
  ReviewInfo,
  ResearchRun,
  StorageInfo,
  TelemetryInfo,
  SessionInfo,
  CameraConnectBody,
  SessionStartBody,
  Disposition,
} from '../types'

const BASE = '/api/v1'

async function req<T>(
  path: string,
  options: RequestInit = {},
  timeoutMs = 8000,
): Promise<T> {
  const ctrl = new AbortController()
  const timer = setTimeout(() => ctrl.abort(), timeoutMs)
  try {
    const res = await fetch(BASE + path, {
      ...options,
      signal: ctrl.signal,
      headers: { 'Content-Type': 'application/json', ...options.headers },
    })
    clearTimeout(timer)
    if (!res.ok) {
      let detail = `HTTP ${res.status}`
      try {
        const body = await res.json()
        detail = body.detail ?? detail
      } catch (_) {}
      throw new Error(detail)
    }
    if (res.status === 204) return undefined as T
    return res.json() as Promise<T>
  } catch (err) {
    clearTimeout(timer)
    throw err
  }
}

export const api = {
  // Health
  health: () => req<HealthInfo>('/health'),

  // Live status
  liveState: () => req<LiveState>('/status/live'),
  telemetry: () => req<TelemetryInfo>('/status/telemetry'),

  // Camera
  cameraConnect: (body: CameraConnectBody) =>
    req<{ status: string; url: string }>('/camera/connect', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  cameraDisconnect: () =>
    req<{ status: string }>('/camera/connect', { method: 'DELETE' }),
  inferencePause: () =>
    req<{ status: string }>('/camera/inference/pause', { method: 'POST' }),
  inferenceResume: () =>
    req<{ status: string }>('/camera/inference/resume', { method: 'POST' }),
  confirmFraming: () =>
    req<{ status: string }>('/camera/inference/confirm-framing', { method: 'POST' }),
  clearFraming: () =>
    req<{ status: string }>('/camera/inference/clear-framing', { method: 'POST' }),

  // Sessions
  startSession: (body: SessionStartBody) =>
    req<SessionInfo>('/sessions', { method: 'POST', body: JSON.stringify(body) }),
  listSessions: (limit = 50) =>
    req<SessionInfo[]>(`/sessions?limit=${limit}`),
  getSession: (id: string) => req<SessionInfo>(`/sessions/${id}`),
  pauseSession: (id: string) =>
    req<{ status: string }>(`/sessions/${id}/pause`, { method: 'POST' }),
  resumeSession: (id: string) =>
    req<{ status: string }>(`/sessions/${id}/resume`, { method: 'POST' }),
  finishSession: (id: string) =>
    req<{ status: string }>(`/sessions/${id}/finish`, { method: 'POST' }),
  updateDisposition: (id: string, disposition: Disposition, notes?: string) =>
    req<{ status: string }>(`/sessions/${id}/disposition`, {
      method: 'PATCH',
      body: JSON.stringify({ disposition, notes }),
    }),

  // Evidence
  saveEvidence: (zoneId = 'ZONE-A') =>
    req<{ evidence_id: string; status: string }>('/evidence/save', {
      method: 'POST',
      body: JSON.stringify({ zone_id: zoneId }),
    }),
  getEvidence: (id: string) => req<EvidenceInfo>(`/evidence/${id}`),
  listEvidence: (sessionId: string, limit = 100) =>
    req<EvidenceInfo[]>(`/sessions/${sessionId}/evidence?limit=${limit}`),
  addReview: (evidenceId: string, disposition: Disposition, notes?: string) =>
    req<{ status: string; evidence_id: string; reviewed_at: string }>(
      `/evidence/${evidenceId}/reviews`,
      { method: 'POST', body: JSON.stringify({ disposition, notes }) },
    ),
  listReviews: (evidenceId: string) =>
    req<ReviewInfo[]>(`/evidence/${evidenceId}/reviews`),
  exportSession: (sessionId: string, format: 'json' | 'csv' = 'json') =>
    `/api/v1/sessions/${sessionId}/export?format=${format}`,
  evidenceImageUrl: (evidenceId: string) =>
    `/api/v1/evidence/${evidenceId}/image`,

  // Sessions (generic list with filters)
  listSessionsFiltered: (params: URLSearchParams) =>
    req<SessionInfo[]>(`/sessions?${params}`),

  // Research
  researchRuns: () =>
    req<{ runs: ResearchRun[]; count: number; note?: string }>('/research/runs'),

  // System
  storage: () => req<StorageInfo>('/system/storage'),
  patchSettings: (settings: Record<string, number>) =>
    req<{ updated: Record<string, number> }>('/system/settings', {
      method: 'PATCH',
      body: JSON.stringify(settings),
    }),

  // Generic (for ad-hoc calls)
  get: <T>(path: string) => req<T>(path),
}

// Stream URLs (direct img src - no fetch needed)
export const STREAM_RAW = '/api/v1/stream/raw'
export const STREAM_ANNOTATED = '/api/v1/stream/annotated'
export const WS_URL = '/api/v1/ws/live'
