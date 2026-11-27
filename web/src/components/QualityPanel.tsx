import { CheckCircle, XCircle } from 'lucide-react'
import type { QualityInfo } from '../types'

interface QualityPanelProps {
  quality: QualityInfo | null
}

function QualityBar({ label, value, invert = false }: { label: string; value: number; invert?: boolean }) {
  const pct = Math.round(Math.min(1, Math.max(0, value)) * 100)
  const isOk = invert ? pct < 30 : pct > 50
  const color = isOk ? 'var(--healthy)' : pct > 70 ? 'var(--defect)' : 'var(--review)'

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between' }}>
        <span style={{ fontSize: 11, color: 'var(--muted)' }}>{label}</span>
        <span style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color }}>{pct}%</span>
      </div>
      <div className="quality-bar-track">
        <div
          className="quality-bar-fill"
          style={{ width: `${invert ? 100 - pct : pct}%`, background: color }}
        />
      </div>
    </div>
  )
}

export function QualityPanel({ quality }: QualityPanelProps) {
  return (
    <div className="panel">
      <div className="panel-header">
        <span className="panel-title">Frame Quality</span>
        {quality && (
          quality.is_acceptable
            ? <CheckCircle size={13} color="var(--healthy)" />
            : <XCircle size={13} color="var(--defect)" />
        )}
      </div>

      <div style={{ padding: '10px 12px', display: 'flex', flexDirection: 'column', gap: 8 }}>
        {!quality ? (
          <div style={{ fontSize: 12, color: 'var(--dim)' }}>No quality data</div>
        ) : (
          <>
            <QualityBar label="Brightness" value={quality.brightness / 255} />
            <QualityBar label="Sharpness"  value={quality.blur_score / 100} />
            <QualityBar label="Glare"      value={quality.glare_fraction} invert />

            {quality.flags.length > 0 && (
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, marginTop: 2 }}>
                {quality.flags.map(f => (
                  <span key={f} className="chip chip-review" style={{ fontSize: 9 }}>
                    {f}
                  </span>
                ))}
              </div>
            )}

            {quality.guidance.length > 0 && (
              <div style={{
                fontSize: 11,
                color: 'var(--review)',
                borderTop: '1px solid var(--line)',
                paddingTop: 6,
              }}>
                {quality.guidance[0]}
              </div>
            )}

            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 10, color: 'var(--dim)', marginTop: 2 }}>
              <span>Framing</span>
              <span style={{ color: quality.framing_confirmed ? 'var(--healthy)' : 'var(--muted)' }}>
                {quality.framing_confirmed ? 'Confirmed' : 'Unconfirmed'}
              </span>
            </div>
          </>
        )}
      </div>
    </div>
  )
}
