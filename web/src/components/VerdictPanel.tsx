import { AlertTriangle, HelpCircle, CheckCircle, XCircle } from 'lucide-react'
import type { LiveState, Verdict } from '../types'

interface VerdictPanelProps {
  liveState: LiveState | null
}

function VerdictIcon({ verdict }: { verdict: Verdict }) {
  switch (verdict) {
    case 'DEFECT_FOUND':      return <AlertTriangle size={22} color="var(--defect)" />
    case 'REVIEW_REQUIRED':   return <HelpCircle    size={22} color="var(--review)" />
    case 'NO_DEFECT_OBSERVED': return <CheckCircle  size={22} color="var(--healthy)" />
    case 'RECAPTURE_REQUIRED': return <XCircle      size={22} color="var(--review)" />
    default:                   return <XCircle      size={22} color="var(--offline)" />
  }
}

function verdictColor(verdict: Verdict): string {
  switch (verdict) {
    case 'DEFECT_FOUND':       return 'var(--defect)'
    case 'REVIEW_REQUIRED':    return 'var(--review)'
    case 'NO_DEFECT_OBSERVED': return 'var(--healthy)'
    case 'RECAPTURE_REQUIRED': return 'var(--review)'
    default:                   return 'var(--muted)'
  }
}

export function VerdictPanel({ liveState }: VerdictPanelProps) {
  const verdict: Verdict = liveState?.verdict ?? 'UNAVAILABLE'
  const reason = liveState?.verdict_reason ?? 'No data received'
  const detectionCount = liveState?.detections?.length ?? 0
  const color = verdictColor(verdict)

  return (
    <div className="panel">
      <div className="panel-header">
        <span className="panel-title">Verdict</span>
        {liveState?.inference_executed && (
          <span style={{ fontSize: 10, color: 'var(--healthy)', fontFamily: 'var(--font-mono)' }}>
            INF
          </span>
        )}
      </div>

      <div style={{ padding: '12px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 8 }}>
          <VerdictIcon verdict={verdict} />
          <div style={{ display: 'flex', flexDirection: 'column' }}>
            <span style={{
              fontFamily: 'var(--font-display)',
              fontWeight: 700,
              fontSize: 13,
              color,
              letterSpacing: '0.03em',
              textTransform: 'uppercase',
            }}>
              {verdict.replace(/_/g, ' ')}
            </span>
            {detectionCount > 0 && (
              <span style={{ fontSize: 11, color: 'var(--defect)' }}>
                {detectionCount} detection{detectionCount !== 1 ? 's' : ''}
              </span>
            )}
          </div>
        </div>

        <div style={{
          fontSize: 11,
          color: 'var(--muted)',
          borderTop: '1px solid var(--line)',
          paddingTop: 8,
          lineHeight: 1.6,
        }}>
          {reason}
        </div>

        {verdict === 'NO_DEFECT_OBSERVED' && (
          <div style={{
            marginTop: 8,
            padding: '6px 8px',
            background: 'rgba(97,214,160,0.06)',
            border: '1px solid rgba(97,214,160,0.15)',
            borderRadius: 'var(--radius-sm)',
            fontSize: 10,
            color: 'var(--muted)',
          }}>
            Note: NO_DEFECT_OBSERVED does not certify the board as defect-free.
          </div>
        )}
      </div>
    </div>
  )
}
