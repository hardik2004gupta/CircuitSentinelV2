import type { LiveState } from '../types'

interface TopBarProps {
  liveState: LiveState | null
  socketStatus: 'connecting' | 'connected' | 'disconnected'
  pageTitle: string
}

function CameraStatusPill({ state }: { state: string }) {
  const isOk = state === 'STREAMING'
  const isErr = state === 'ERROR' || state === 'DISCONNECTED'

  let dotClass = 'dot dot-offline'
  if (isOk) dotClass = 'dot dot-healthy dot-pulse'
  if (isErr) dotClass = 'dot dot-defect'

  return (
    <div className="status-pill">
      <span className={dotClass} />
      <span style={{ color: isOk ? 'var(--healthy)' : isErr ? 'var(--defect)' : 'var(--muted)' }}>
        {state.replace('_', ' ')}
      </span>
    </div>
  )
}

function WsPill({ status }: { status: string }) {
  const isOk = status === 'connected'
  return (
    <div className="status-pill" title="WebSocket">
      <span className={`dot ${isOk ? 'dot-healthy' : 'dot-offline'}`} />
      <span style={{ color: isOk ? 'var(--healthy)' : 'var(--muted)', fontSize: 10 }}>
        WS
      </span>
    </div>
  )
}

export function TopBar({ liveState, socketStatus, pageTitle }: TopBarProps) {
  const cameraState = liveState?.camera_state ?? 'NOT_CONNECTED'

  return (
    <header className="topbar">
      <span className="topbar-title font-display">THE SENTINAL</span>
      <span className="topbar-breadcrumb">
        <span className="topbar-breadcrumb-sep">/</span>
        <span>{pageTitle}</span>
      </span>

      <div className="topbar-spacer" />

      <div className="topbar-status-row">
        <CameraStatusPill state={cameraState} />
        <WsPill status={socketStatus} />
      </div>
    </header>
  )
}
