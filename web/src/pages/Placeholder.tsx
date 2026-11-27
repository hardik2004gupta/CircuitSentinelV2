import { Construction } from 'lucide-react'
import { TopBar } from '../components/TopBar'

interface PlaceholderPageProps {
  title: string
  description: string
}

export function PlaceholderPage({ title, description }: PlaceholderPageProps) {
  return (
    <>
      <TopBar liveState={null} socketStatus="disconnected" pageTitle={title} />
      <div className="cockpit-body" style={{ alignItems: 'center', justifyContent: 'center' }}>
        <div style={{
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          gap: 16,
          color: 'var(--muted)',
          maxWidth: 400,
          textAlign: 'center',
        }}>
          <Construction size={40} strokeWidth={1.3} color="var(--dim)" />
          <div>
            <div style={{
              fontFamily: 'var(--font-display)',
              fontSize: 18,
              fontWeight: 700,
              color: 'var(--text)',
              marginBottom: 8,
            }}>
              {title}
            </div>
            <div style={{ fontSize: 13, color: 'var(--muted)', lineHeight: 1.6 }}>
              {description}
            </div>
          </div>
          <div style={{
            padding: '6px 14px',
            background: 'var(--panel)',
            border: '1px solid var(--line)',
            borderRadius: 'var(--radius)',
            fontFamily: 'var(--font-mono)',
            fontSize: 11,
            color: 'var(--accent)',
          }}>
            Phase 8 — Not Yet Implemented
          </div>
        </div>
      </div>
    </>
  )
}
