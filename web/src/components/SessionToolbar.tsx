import { useState } from 'react'
import { Play, Pause, Square, Camera, CheckSquare, Save } from 'lucide-react'
import type { LiveState, SessionState } from '../types'
import { useSession } from '../hooks/useSession'

interface SessionToolbarProps {
  liveState: LiveState | null
  showAnnotated: boolean
  onToggleAnnotated: () => void
}

interface StartSessionDialogProps {
  onStart: (boardLabel: string, zoneId: string) => void
  onClose: () => void
  busy: boolean
}

function StartSessionDialog({ onStart, onClose, busy }: StartSessionDialogProps) {
  const [boardLabel, setBoardLabel] = useState('')
  const [zoneId, setZoneId] = useState('ZONE-A')

  return (
    <div className="connect-drawer">
      <div className="connect-card">
        <div className="connect-card-title font-display">Start Inspection Session</div>
        <div className="connect-form">
          <div className="form-field">
            <label className="form-label">Board Label</label>
            <input
              className="form-input"
              type="text"
              value={boardLabel}
              onChange={e => setBoardLabel(e.target.value)}
              placeholder="e.g. PCB-2024-001-A"
              autoFocus
            />
          </div>
          <div className="form-field">
            <label className="form-label">Zone ID</label>
            <input
              className="form-input"
              type="text"
              value={zoneId}
              onChange={e => setZoneId(e.target.value)}
              placeholder="e.g. ZONE-A"
            />
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            <button className="btn" style={{ flex: 1 }} onClick={onClose}>Cancel</button>
            <button
              className="btn btn-primary"
              style={{ flex: 1 }}
              disabled={!boardLabel.trim() || busy}
              onClick={() => onStart(boardLabel.trim(), zoneId.trim() || 'ZONE-A')}
            >
              {busy ? 'Starting…' : 'Start Session'}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

export function SessionToolbar({ liveState, showAnnotated, onToggleAnnotated }: SessionToolbarProps) {
  const session = useSession()
  const [showStartDialog, setShowStartDialog] = useState(false)

  const sessionState: SessionState = liveState?.session_state ?? 'IDLE'
  const sessionId = liveState?.session_id
  const cameraConnected = liveState?.camera_state === 'STREAMING'

  const handleStart = async (boardLabel: string, zoneId: string) => {
    const result = await session.start(boardLabel, zoneId)
    if (result) setShowStartDialog(false)
  }

  return (
    <>
      <div className="session-toolbar">
        {/* Session controls */}
        {sessionState === 'IDLE' && (
          <button
            className="btn btn-primary btn-sm"
            disabled={!cameraConnected || session.busy}
            onClick={() => setShowStartDialog(true)}
          >
            <Play size={12} />
            Start Session
          </button>
        )}

        {sessionState === 'INSPECTING' && (
          <>
            <button
              className="btn btn-sm"
              disabled={session.busy}
              onClick={() => sessionId && session.pause(sessionId)}
            >
              <Pause size={12} />
              Pause
            </button>
            <button
              className="btn btn-sm"
              disabled={session.busy}
              onClick={() => sessionId && session.finish(sessionId)}
            >
              <Square size={12} />
              Finish
            </button>
          </>
        )}

        {sessionState === 'PAUSED' && (
          <>
            <button
              className="btn btn-primary btn-sm"
              disabled={session.busy}
              onClick={() => sessionId && session.resume(sessionId)}
            >
              <Play size={12} />
              Resume
            </button>
            <button
              className="btn btn-sm"
              disabled={session.busy}
              onClick={() => sessionId && session.finish(sessionId)}
            >
              <Square size={12} />
              Finish
            </button>
          </>
        )}

        {sessionState === 'FINALIZED' && (
          <span className="chip chip-muted">Session Finalized</span>
        )}

        {sessionId && (
          <span style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--muted)' }}>
            {sessionId.slice(0, 8)}
          </span>
        )}

        <div className="toolbar-sep" />

        {/* Framing controls */}
        {cameraConnected && (
          <>
            <button
              className="btn btn-sm"
              onClick={() => {/* confirmFraming from outside */}}
              title="Confirm board framing for current zone"
            >
              <CheckSquare size={12} />
              Confirm Framing
            </button>
          </>
        )}

        {/* Evidence save */}
        {sessionState === 'INSPECTING' && (
          <button
            className="btn btn-sm"
            disabled={session.busy}
            onClick={() => session.saveEvidence(liveState?.session_id ? 'ZONE-A' : 'ZONE-A')}
            title="Save current frame as evidence"
          >
            <Save size={12} />
            Save Evidence
          </button>
        )}

        <div style={{ flex: 1 }} />

        {/* Stream toggle */}
        <button
          className={`btn btn-sm${showAnnotated ? ' btn-primary' : ''}`}
          onClick={onToggleAnnotated}
          title={showAnnotated ? 'Switch to raw stream' : 'Switch to annotated stream'}
        >
          <Camera size={12} />
          {showAnnotated ? 'Annotated' : 'Raw'}
        </button>
      </div>

      {showStartDialog && (
        <StartSessionDialog
          onStart={handleStart}
          onClose={() => setShowStartDialog(false)}
          busy={session.busy}
        />
      )}
    </>
  )
}
