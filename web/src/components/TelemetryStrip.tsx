import type { TelemetryInfo, LiveState } from '../types'

interface TelemetryStripProps {
  telemetry: TelemetryInfo | null
  liveState: LiveState | null
}

interface CellProps {
  label: string
  value: string
  color?: string
  sub?: string
}

function Cell({ label, value, color, sub }: CellProps) {
  return (
    <div className="telemetry-cell">
      <div className="metric-label">{label}</div>
      <div className="metric-value" style={{ color: color ?? 'var(--text)' }}>
        {value}
      </div>
      {sub && <div style={{ fontSize: 10, color: 'var(--dim)' }}>{sub}</div>}
    </div>
  )
}

function cpuColor(pct: number): string {
  if (pct > 85) return 'var(--defect)'
  if (pct > 60) return 'var(--review)'
  return 'var(--text)'
}

export function TelemetryStrip({ telemetry, liveState }: TelemetryStripProps) {
  const cpu    = telemetry?.sys_cpu_pct
  const ram    = telemetry?.rss_mb
  const fps    = liveState?.inference_fps ?? telemetry?.inference_fps
  const lat    = liveState?.last_latency_ms ?? telemetry?.last_latency_ms
  const sched  = telemetry?.scheduler_state ?? '—'
  const tgtFps = telemetry?.target_fps

  return (
    <div className="telemetry-strip">
      <Cell
        label="CPU"
        value={cpu != null ? `${cpu.toFixed(1)}%` : '—'}
        color={cpu != null ? cpuColor(cpu) : undefined}
        sub="system"
      />
      <Cell
        label="RAM"
        value={ram != null ? `${ram.toFixed(0)}` : '—'}
        sub="MB RSS"
      />
      <Cell
        label="Inf FPS"
        value={fps != null ? fps.toFixed(1) : '—'}
        sub={tgtFps != null ? `tgt ${tgtFps.toFixed(0)}` : undefined}
      />
      <Cell
        label="Latency"
        value={lat != null ? `${Math.round(lat)}` : '—'}
        sub="ms"
        color={lat != null && lat > 500 ? 'var(--review)' : undefined}
      />
      <Cell
        label="Scheduler"
        value={sched}
        color={
          sched === 'OVERLOADED' ? 'var(--defect)' :
          sched === 'PRESSURE'   ? 'var(--review)' :
          sched === 'NORMAL'     ? 'var(--healthy)' : undefined
        }
      />
      <Cell
        label="Session"
        value={liveState?.session_state ?? '—'}
        color={
          liveState?.session_state === 'INSPECTING' ? 'var(--accent)' :
          liveState?.session_state === 'PAUSED'     ? 'var(--review)' : undefined
        }
      />
    </div>
  )
}
