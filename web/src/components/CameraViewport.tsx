import { useState, useCallback } from 'react'
import { Camera, AlertTriangle, Loader } from 'lucide-react'
import { STREAM_RAW, STREAM_ANNOTATED } from '../api/client'
import { useCamera } from '../hooks/useCamera'
import type { LiveState, Verdict } from '../types'

interface CameraViewportProps {
  liveState: LiveState | null
  showAnnotated: boolean
}

function verdictClass(verdict: Verdict): string {
  switch (verdict) {
    case 'DEFECT_FOUND':      return 'defect'
    case 'REVIEW_REQUIRED':   return 'review'
    case 'NO_DEFECT_OBSERVED': return 'healthy'
    default:                   return 'offline'
  }
}

function verdictLabel(verdict: Verdict): string {
  switch (verdict) {
    case 'DEFECT_FOUND':       return 'DEFECT FOUND'
    case 'REVIEW_REQUIRED':    return 'REVIEW REQUIRED'
    case 'NO_DEFECT_OBSERVED': return 'NO DEFECT OBSERVED'
    case 'RECAPTURE_REQUIRED': return 'RECAPTURE REQUIRED'
    default:                   return 'UNAVAILABLE'
  }
}

interface ConnectDrawerProps {
  camera: ReturnType<typeof useCamera>
  onClose: () => void
}

function ConnectDrawer({ camera, onClose }: ConnectDrawerProps) {
  const [url, setUrl] = useState('http://192.168.1.100:8080/video')
  const [width, setWidth] = useState('1280')
  const [height, setHeight] = useState('720')
  const [fps, setFps] = useState('15')

  const handleSubmit = useCallback(async (e: React.FormEvent) => {
    e.preventDefault()
    await camera.connect(url, Number(width), Number(height), Number(fps))
    if (!camera.error) onClose()
  }, [camera, url, width, height, fps, onClose])

  return (
    <div className="connect-drawer">
      <div className="connect-card">
        <div className="connect-card-title font-display">Connect Camera</div>

        {camera.error && (
          <div style={{ padding: '8px 10px', background: 'var(--defect-dim)', border: '1px solid var(--defect)', borderRadius: 'var(--radius-sm)', fontSize: 12, color: 'var(--defect)' }}>
            {camera.error}
          </div>
        )}

        <form className="connect-form" onSubmit={handleSubmit}>
          <div className="form-field">
            <label className="form-label">MJPEG Stream URL</label>
            <input
              className="form-input"
              type="url"
              value={url}
              onChange={e => setUrl(e.target.value)}
              placeholder="http://192.168.x.x:8080/video"
              required
            />
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 8 }}>
            <div className="form-field">
              <label className="form-label">Width</label>
              <input className="form-input" type="number" value={width} onChange={e => setWidth(e.target.value)} min="320" max="3840" />
            </div>
            <div className="form-field">
              <label className="form-label">Height</label>
              <input className="form-input" type="number" value={height} onChange={e => setHeight(e.target.value)} min="240" max="2160" />
            </div>
            <div className="form-field">
              <label className="form-label">FPS</label>
              <input className="form-input" type="number" value={fps} onChange={e => setFps(e.target.value)} min="1" max="60" />
            </div>
          </div>

          <div style={{ display: 'flex', gap: 8 }}>
            <button type="button" className="btn" style={{ flex: 1 }} onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" style={{ flex: 1 }} disabled={camera.connecting}>
              {camera.connecting ? <><span className="spinner" style={{ width: 12, height: 12 }} /> Connecting…</> : 'Connect'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

export function CameraViewport({ liveState, showAnnotated }: CameraViewportProps) {
  const camera = useCamera()
  const [showDrawer, setShowDrawer] = useState(false)

  const cameraState = liveState?.camera_state ?? 'NOT_CONNECTED'
  const isConnected = cameraState === 'STREAMING'
  const verdict = liveState?.verdict ?? 'UNAVAILABLE'
  const streamUrl = showAnnotated ? STREAM_ANNOTATED : STREAM_RAW

  return (
    <div className="camera-frame">
      {isConnected ? (
        <>
          <img
            className="camera-feed"
            src={streamUrl}
            alt="PCB camera feed"
          />

          {/* Verdict overlay badge */}
          {verdict !== 'UNAVAILABLE' && (
            <div className={`verdict-badge ${verdictClass(verdict)}`}>
              {verdict === 'DEFECT_FOUND' && <AlertTriangle size={13} />}
              {verdictLabel(verdict)}
            </div>
          )}

          {/* Frame stats */}
          <div className="frame-stats">
            <div className="frame-stat">
              {liveState?.inference_fps?.toFixed(1) ?? '—'} fps
            </div>
            {liveState?.last_latency_ms != null && (
              <div className="frame-stat">
                {Math.round(liveState.last_latency_ms)} ms
              </div>
            )}
            <div className="frame-stat">
              {showAnnotated ? 'ANNOTATED' : 'RAW'}
            </div>
          </div>
        </>
      ) : (
        <div className="camera-overlay">
          {cameraState === 'CONNECTING' ? (
            <div className="camera-placeholder">
              <Loader className="camera-placeholder-icon" strokeWidth={1.5} />
              <div className="camera-placeholder-title">Connecting…</div>
            </div>
          ) : (
            <div className="camera-placeholder">
              <Camera className="camera-placeholder-icon" strokeWidth={1.3} />
              <div className="camera-placeholder-title">No Camera Source</div>
              <div className="camera-placeholder-sub">Configure a MJPEG stream to begin inspection</div>
              <button
                className="btn btn-primary"
                style={{ marginTop: 8 }}
                onClick={() => setShowDrawer(true)}
              >
                Connect Camera
              </button>
            </div>
          )}
        </div>
      )}

      {showDrawer && (
        <ConnectDrawer camera={camera} onClose={() => setShowDrawer(false)} />
      )}
    </div>
  )
}
