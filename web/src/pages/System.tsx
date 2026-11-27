import { useEffect, useState, useCallback } from 'react'
import { Monitor, RefreshCw, Save } from 'lucide-react'
import { api } from '../api/client'
import type { HealthInfo, TelemetryInfo, StorageInfo } from '../types'
import '../styles/secondary.css'

function bytes(n: number): string {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / 1024 / 1024).toFixed(2)} MB`
}

export function SystemPage() {
  const [health, setHealth] = useState<HealthInfo | null>(null)
  const [telemetry, setTelemetry] = useState<TelemetryInfo | null>(null)
  const [storage, setStorage] = useState<StorageInfo | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  // Settings form state
  const [targetFps, setTargetFps] = useState('6')
  const [cpuTarget, setCpuTarget] = useState('50')
  const [staleTimeout, setStaleTimeout] = useState('2.0')
  const [saving, setSaving] = useState(false)
  const [saveMsg, setSaveMsg] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [h, t, s] = await Promise.all([
        api.health(),
        api.telemetry(),
        api.storage(),
      ])
      setHealth(h)
      setTelemetry(t)
      setStorage(s)
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Failed to load system info')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { load() }, [load])

  const handleSaveSettings = async () => {
    setSaving(true)
    setSaveMsg(null)
    try {
      const updates: Record<string, number> = {}
      const fps = parseFloat(targetFps)
      const cpu = parseFloat(cpuTarget)
      const stale = parseFloat(staleTimeout)
      if (!isNaN(fps)) updates.target_inference_fps = fps
      if (!isNaN(cpu)) updates.cpu_target_pct = cpu
      if (!isNaN(stale)) updates.stale_frame_timeout_s = stale
      const result = await api.patchSettings(updates)
      setSaveMsg(`Updated: ${Object.keys(result.updated).join(', ')}`)
      await load()
    } catch (e: unknown) {
      setSaveMsg(`Error: ${e instanceof Error ? e.message : 'unknown'}`)
    } finally {
      setSaving(false)
    }
  }

  const statusColor = (ok: boolean | undefined) =>
    ok === true ? 'ok' : ok === false ? 'err' : 'offline'

  return (
    <div className="page">
      <div className="page-header">
        <Monitor size={16} style={{ color: 'var(--accent)' }} />
        <span className="page-title">System Console</span>
        <span className="page-subtitle">Health, hardware, model configuration, resource management</span>
        <span style={{ flex: 1 }} />
        <button
          className="chip"
          onClick={load}
          style={{ display: 'flex', alignItems: 'center', gap: 4 }}
          disabled={loading}
        >
          <RefreshCw size={12} /> Refresh
        </button>
      </div>

      <div className="page-body">
        {loading && (
          <div className="empty-state"><div className="spinner" /><p>Loading system status…</p></div>
        )}

        {error && (
          <div style={{ color: 'var(--defect)', fontSize: '0.8rem', marginBottom: 16 }}>
            Error: {error}
          </div>
        )}

        {!loading && health && telemetry && (
          <div className="detail-layout">
            {/* Left column */}
            <div>
              {/* System health */}
              <div className="info-card">
                <div className="info-card-title">System Health</div>
                <div className="health-row">
                  <div className={`health-dot ${statusColor(health.model_ok)}`} />
                  <span>Inference Model</span>
                  <span style={{ marginLeft: 'auto', color: 'var(--muted)', fontSize: '0.7rem' }}>
                    {health.model_ok ? 'Loaded (OpenVINO CPU)' : 'NOT LOADED'}
                  </span>
                </div>
                <div className="health-row">
                  <div className={`health-dot ${statusColor(health.db_ok)}`} />
                  <span>SQLite Database</span>
                  <span style={{ marginLeft: 'auto', color: 'var(--muted)', fontSize: '0.7rem' }}>
                    {health.db_ok ? 'WAL mode, online' : 'UNAVAILABLE'}
                  </span>
                </div>
                <div className="health-row">
                  <div className={`health-dot ${health.camera_state === 'STREAMING' ? 'ok' : 'offline'}`} />
                  <span>Camera Source</span>
                  <span style={{ marginLeft: 'auto', color: 'var(--muted)', fontSize: '0.7rem' }}>
                    {health.camera_state}
                  </span>
                </div>
                <div className="health-row">
                  <div className={`health-dot ${health.session_state === 'INSPECTING' ? 'ok' : 'offline'}`} />
                  <span>Inspection Session</span>
                  <span style={{ marginLeft: 'auto', color: 'var(--muted)', fontSize: '0.7rem' }}>
                    {health.session_state}
                  </span>
                </div>
                {health.warnings.length > 0 && (
                  <div style={{ marginTop: 8 }}>
                    {health.warnings.map((w, i) => (
                      <div key={i} style={{ color: 'var(--review)', fontSize: '0.7rem', padding: '2px 0' }}>
                        ⚠ {w}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Model provenance */}
              <div className="info-card">
                <div className="info-card-title">Model Provenance</div>
                <div className="info-row">
                  <span className="label">Runtime</span>
                  <span className="value">OpenVINO FP32 CPU</span>
                </div>
                <div className="info-row">
                  <span className="label">Architecture</span>
                  <span className="value">YOLOv8 nano</span>
                </div>
                <div className="info-row">
                  <span className="label">Input Size</span>
                  <span className="value">416 × 416 px</span>
                </div>
                <div className="info-row">
                  <span className="label">Domain</span>
                  <span className="value">PCB bare-board defects</span>
                </div>
                <div className="info-row">
                  <span className="label">Classes</span>
                  <span className="value">missing_hole, mouse_bite, open_circuit, short, spur, spurious_copper</span>
                </div>
                <div className="info-row">
                  <span className="label">SHA-256</span>
                  <span className="value" style={{ wordBreak: 'break-all', fontSize: '0.6rem' }}>
                    {health.model_sha256 || 'Not recorded'}
                  </span>
                </div>
                <div className="info-row">
                  <span className="label">App Version</span>
                  <span className="value">{health.app_version}</span>
                </div>
                <div className="info-row">
                  <span className="label">Started At</span>
                  <span className="value" style={{ fontSize: '0.65rem' }}>
                    {new Date(health.started_at).toLocaleString()}
                  </span>
                </div>
              </div>

              {/* Live resource metrics */}
              <div className="info-card">
                <div className="info-card-title">Live Resource Metrics</div>
                <div className="info-row">
                  <span className="label">System CPU</span>
                  <span className="value">{telemetry.sys_cpu_pct.toFixed(1)}%</span>
                </div>
                <div className="info-row">
                  <span className="label">RSS Memory</span>
                  <span className="value">{telemetry.rss_mb.toFixed(1)} MB</span>
                </div>
                <div className="info-row">
                  <span className="label">Inference FPS</span>
                  <span className="value">{telemetry.inference_fps.toFixed(1)}</span>
                </div>
                <div className="info-row">
                  <span className="label">Target FPS</span>
                  <span className="value">{telemetry.target_fps.toFixed(1)}</span>
                </div>
                <div className="info-row">
                  <span className="label">Last Latency</span>
                  <span className="value">{telemetry.last_latency_ms.toFixed(1)} ms</span>
                </div>
                <div className="info-row">
                  <span className="label">Scheduler</span>
                  <span className="value">{telemetry.scheduler_state}</span>
                </div>
              </div>

              {/* Storage */}
              {storage && (
                <div className="info-card">
                  <div className="info-card-title">Storage</div>
                  <div className="info-row">
                    <span className="label">Database Size</span>
                    <span className="value">{bytes(storage.db_size_bytes)}</span>
                  </div>
                  <div className="info-row">
                    <span className="label">Evidence Files</span>
                    <span className="value">{storage.evidence_count} images ({bytes(storage.evidence_dir_size_bytes)})</span>
                  </div>
                  <div className="info-row">
                    <span className="label">DB Path</span>
                    <span className="value" style={{ fontSize: '0.6rem', wordBreak: 'break-all' }}>
                      {storage.db_path}
                    </span>
                  </div>
                  <div className="info-row">
                    <span className="label">Evidence Dir</span>
                    <span className="value" style={{ fontSize: '0.6rem', wordBreak: 'break-all' }}>
                      {storage.evidence_dir}
                    </span>
                  </div>
                </div>
              )}
            </div>

            {/* Right column — settings */}
            <div>
              <div className="info-card">
                <div className="info-card-title">Runtime Settings</div>
                <p style={{ fontSize: '0.7rem', color: 'var(--muted)', marginBottom: 12 }}>
                  Adjust runtime-safe parameters. Changes apply immediately but are not persisted across restarts.
                </p>
                <div className="settings-form">
                  <div>
                    <label htmlFor="set-fps">Target Inference FPS</label>
                    <input
                      id="set-fps"
                      type="number"
                      min="1"
                      max="30"
                      step="0.5"
                      value={targetFps}
                      onChange={e => setTargetFps(e.target.value)}
                    />
                  </div>
                  <div>
                    <label htmlFor="set-cpu">CPU Target % (budget)</label>
                    <input
                      id="set-cpu"
                      type="number"
                      min="10"
                      max="90"
                      step="5"
                      value={cpuTarget}
                      onChange={e => setCpuTarget(e.target.value)}
                    />
                  </div>
                  <div>
                    <label htmlFor="set-stale">Stale Frame Timeout (s)</label>
                    <input
                      id="set-stale"
                      type="number"
                      min="0.5"
                      max="10"
                      step="0.5"
                      value={staleTimeout}
                      onChange={e => setStaleTimeout(e.target.value)}
                    />
                  </div>

                  {saveMsg && (
                    <div style={{
                      fontSize: '0.7rem',
                      color: saveMsg.startsWith('Error') ? 'var(--defect)' : 'var(--healthy)',
                      padding: '4px 0',
                    }}>
                      {saveMsg}
                    </div>
                  )}

                  <button
                    className="settings-save-btn"
                    onClick={handleSaveSettings}
                    disabled={saving}
                    style={{ display: 'flex', alignItems: 'center', gap: 6 }}
                  >
                    <Save size={12} />
                    {saving ? 'Saving…' : 'Apply Settings'}
                  </button>
                </div>
              </div>

              {/* Architecture note */}
              <div className="info-card" style={{ marginTop: 'calc(var(--space) * 2)' }}>
                <div className="info-card-title">Architecture</div>
                <div style={{ fontSize: '0.7rem', color: 'var(--muted)', lineHeight: 1.6 }}>
                  <div style={{ marginBottom: 6 }}>Modular monolith — single Python process, single Uvicorn worker, single SQLite database.</div>
                  <div style={{ marginBottom: 6 }}>Camera → Capture thread (mailbox) → Adaptive scheduler → Quality gate → YOLOv8/OpenVINO → Temporal consistency → Decision policy → Result mailbox → WebSocket broadcast</div>
                  <div>CPU budget enforced by AdaptiveScheduler. No GPU, no Redis, no cloud services.</div>
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
