import type { Detection } from '../types'

interface DetectionRegisterProps {
  detections: Detection[]
}

function confidenceBar(value: number) {
  const pct = Math.round(value * 100)
  const color = pct >= 80 ? 'var(--defect)' : pct >= 60 ? 'var(--review)' : 'var(--muted)'
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 6, minWidth: 70 }}>
      <div className="quality-bar-track" style={{ flex: 1 }}>
        <div
          className="quality-bar-fill"
          style={{ width: `${pct}%`, background: color }}
        />
      </div>
      <span style={{ fontFamily: 'var(--font-mono)', fontSize: 10, color: 'var(--muted)', minWidth: 30 }}>
        {pct}%
      </span>
    </div>
  )
}

export function DetectionRegister({ detections }: DetectionRegisterProps) {
  return (
    <div className="panel">
      <div className="panel-header">
        <span className="panel-title">Detections</span>
        <span style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--muted)' }}>
          {detections.length}
        </span>
      </div>

      <div style={{ padding: '4px 0' }}>
        {detections.length === 0 ? (
          <div style={{ padding: '12px', fontSize: 12, color: 'var(--dim)', textAlign: 'center' }}>
            No active detections
          </div>
        ) : (
          detections.map((d, i) => (
            <div key={i} className="detection-row">
              <span className="dot dot-defect" style={{ flexShrink: 0 }} />
              <span className="detection-class">{d.class_name}</span>
              {confidenceBar(d.confidence_raw)}
              {d.confirmed && (
                <span className="chip chip-defect" style={{ fontSize: 9, padding: '1px 5px' }}>
                  CONF
                </span>
              )}
            </div>
          ))
        )}
      </div>
    </div>
  )
}
