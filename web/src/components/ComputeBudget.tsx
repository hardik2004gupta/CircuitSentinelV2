import type { TelemetryInfo } from '../types'

interface ComputeBudgetProps {
  telemetry: TelemetryInfo | null
}

function ArcGauge({ value, max, label, color }: {
  value: number; max: number; label: string; color: string
}) {
  const pct = Math.min(1, value / max)
  const r = 28
  const cx = 36
  const cy = 36
  const circumference = Math.PI * r  // half circle arc length
  const dash = circumference * pct
  const gap = circumference - dash

  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 4 }}>
      <svg width={72} height={42} viewBox="0 0 72 44">
        {/* Track */}
        <path
          d={`M ${cx - r},${cy} A ${r},${r} 0 0 1 ${cx + r},${cy}`}
          fill="none"
          stroke="var(--line)"
          strokeWidth={5}
          strokeLinecap="round"
        />
        {/* Fill */}
        <path
          d={`M ${cx - r},${cy} A ${r},${r} 0 0 1 ${cx + r},${cy}`}
          fill="none"
          stroke={color}
          strokeWidth={5}
          strokeLinecap="round"
          strokeDasharray={`${dash} ${gap + 1}`}
          style={{ transition: 'stroke-dasharray 0.4s ease' }}
        />
        <text
          x={cx}
          y={cy - 2}
          textAnchor="middle"
          fill="var(--text)"
          fontSize={11}
          fontFamily="var(--font-mono)"
          fontWeight={500}
        >
          {value.toFixed(1)}%
        </text>
      </svg>
      <span style={{ fontSize: 10, color: 'var(--muted)', letterSpacing: '0.06em', textTransform: 'uppercase' }}>
        {label}
      </span>
    </div>
  )
}

export function ComputeBudget({ telemetry }: ComputeBudgetProps) {
  const cpu = telemetry?.sys_cpu_pct ?? 0
  const cpuColor = cpu > 85 ? 'var(--defect)' : cpu > 60 ? 'var(--review)' : 'var(--healthy)'

  return (
    <div className="panel">
      <div className="panel-header">
        <span className="panel-title">Compute Budget</span>
        <span style={{ fontSize: 10, color: cpu > 50 ? 'var(--review)' : 'var(--muted)' }}>
          Target ≤50%
        </span>
      </div>

      <div style={{ padding: '10px 12px', display: 'flex', justifyContent: 'space-around' }}>
        <ArcGauge value={cpu} max={100} label="CPU" color={cpuColor} />
        <div style={{ display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: 8, minWidth: 90 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11 }}>
            <span style={{ color: 'var(--muted)' }}>RAM</span>
            <span style={{ fontFamily: 'var(--font-mono)' }}>
              {telemetry?.rss_mb != null ? `${telemetry.rss_mb.toFixed(0)} MB` : '—'}
            </span>
          </div>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11 }}>
            <span style={{ color: 'var(--muted)' }}>Inf FPS</span>
            <span style={{ fontFamily: 'var(--font-mono)' }}>
              {telemetry?.inference_fps != null ? telemetry.inference_fps.toFixed(1) : '—'}
            </span>
          </div>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11 }}>
            <span style={{ color: 'var(--muted)' }}>Tgt FPS</span>
            <span style={{ fontFamily: 'var(--font-mono)' }}>
              {telemetry?.target_fps != null ? telemetry.target_fps.toFixed(0) : '—'}
            </span>
          </div>
        </div>
      </div>
    </div>
  )
}
