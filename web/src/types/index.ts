// API response types matching app/schemas.py Pydantic models

export interface Detection {
  class_id: number
  class_name: string
  x1: number
  y1: number
  x2: number
  y2: number
  confidence_raw: number
  confidence_calibrated: number | null
  confirmed: boolean
  temporal_support: number
}

export interface QualityInfo {
  brightness: number
  blur_score: number
  glare_fraction: number
  framing_confirmed: boolean
  is_acceptable: boolean
  flags: string[]
  guidance: string[]
  quality_ms: number
}

export interface TimingInfo {
  preprocess_ms: number
  model_ms: number
  postprocess_ms: number
  total_ms: number
  receipt_to_result_ms: number
}

export type Verdict =
  | 'UNAVAILABLE'
  | 'RECAPTURE_REQUIRED'
  | 'DEFECT_FOUND'
  | 'REVIEW_REQUIRED'
  | 'NO_DEFECT_OBSERVED'

export type CameraState =
  | 'NOT_CONNECTED'
  | 'CONNECTING'
  | 'STREAMING'
  | 'DISCONNECTED'
  | 'ERROR'

export type SessionState = 'IDLE' | 'INSPECTING' | 'PAUSED' | 'FINALIZED'

export type SchedulerState = 'NORMAL' | 'PRESSURE' | 'OVERLOADED' | 'RECOVERING'

export interface LiveState {
  verdict: Verdict
  verdict_reason: string
  session_state: SessionState
  detections: Detection[]
  inference_fps: number
  last_latency_ms: number
  frame_id: number
  frame_received_utc: string
  inference_executed: boolean
  quality: QualityInfo | null
  timing: TimingInfo | null
  camera_state: CameraState
  session_id: string | null
  source_generation: string
}

export interface HealthInfo {
  status: 'ok' | 'degraded'
  model_ok: boolean
  db_ok: boolean
  camera_state: CameraState
  session_state: SessionState
  warnings: string[]
  started_at: string
  model_sha256: string
  app_version: string
}

export interface TelemetryInfo {
  sys_cpu_pct: number
  rss_mb: number
  inference_fps: number
  last_latency_ms: number
  scheduler_state: SchedulerState
  target_fps: number
  camera_state: CameraState
  session_state: SessionState
  session_id: string | null
  sampled_at: string
}

export interface SessionInfo {
  session_id: string
  board_label: string
  zone_id: string
  started_at: string
  state: SessionState
  model_sha256: string | null
  finished_at: string | null
  operator_disposition: string
  notes: string | null
}

export interface CameraConnectBody {
  url: string
  width: number
  height: number
  fps: number
}

export interface SessionStartBody {
  board_label: string
  zone_id: string
}

export interface ApiError {
  detail: string
}

export type Disposition =
  | 'pending'
  | 'confirmed_defect'
  | 'operator_cleared'
  | 'inconclusive'

export interface AppEvent {
  id: number
  timestamp: string
  kind: string
  message: string
}

export interface EvidenceInfo {
  evidence_id: string
  session_id: string
  frame_id: number
  zone_id: string
  captured_at: string
  verdict: string
  image_path: string | null
  quality: Record<string, unknown> | null
  timing: Record<string, unknown> | null
  reason_codes: string[] | null
}

export interface ReviewInfo {
  evidence_id: string
  reviewed_at: string
  disposition: string
  notes: string | null
}

export interface StorageInfo {
  db_size_bytes: number
  evidence_dir_size_bytes: number
  evidence_count: number
  db_path: string
  evidence_dir: string
}

export interface ResearchRun {
  filename: string
  data: Record<string, unknown>
}

export interface SessionSummary extends SessionInfo {
  evidence_count?: number
  defect_count?: number
  review_count?: number
}
