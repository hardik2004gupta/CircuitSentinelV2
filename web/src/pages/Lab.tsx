import { useEffect, useState } from 'react'
import { FlaskConical, AlertTriangle, RefreshCw } from 'lucide-react'
import { api } from '../api/client'
import type { ResearchRun } from '../types'
import '../styles/secondary.css'

function formatValue(v: unknown): string {
  if (v === null || v === undefined) return '—'
  if (typeof v === 'number') return v.toFixed(4)
  return String(v)
}

function MetricCard({ label, value, unit }: { label: string; value: unknown; unit?: string }) {
  const isNA = value === null || value === undefined || value === 'NOT_EVALUATED'
  return (
    <div className="metric-card">
      <div className="metric-label">{label}</div>
      {isNA ? (
        <div className="metric-not-evaluated">Not evaluated</div>
      ) : (
        <div className="metric-value">
          {formatValue(value)}
          {unit && <span className="metric-unit">{unit}</span>}
        </div>
      )}
    </div>
  )
}

function RunSection({ run }: { run: ResearchRun }) {
  const d = run.data
  return (
    <div style={{ marginBottom: 'calc(var(--space) * 4)' }}>
      <div
        className="info-card-title"
        style={{ marginBottom: 12, fontSize: '0.75rem', color: 'var(--text)' }}
      >
        {run.filename}
      </div>

      <div className="metric-grid">
        {Object.entries(d).map(([key, val]) => {
          if (typeof val === 'object' && val !== null && !Array.isArray(val)) {
            return Object.entries(val as Record<string, unknown>).map(([k2, v2]) => (
              <MetricCard key={`${key}.${k2}`} label={`${key} / ${k2}`} value={v2} />
            ))
          }
          return <MetricCard key={key} label={key} value={val} />
        })}
      </div>
    </div>
  )
}

export function LabPage() {
  const [runs, setRuns] = useState<ResearchRun[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [note, setNote] = useState<string | null>(null)

  const load = async () => {
    setLoading(true)
    setError(null)
    try {
      const result = await api.researchRuns()
      setRuns(result.runs)
      setNote(result.note ?? null)
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Failed to load research runs')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [])

  return (
    <div className="page">
      <div className="page-header">
        <FlaskConical size={16} style={{ color: 'var(--accent)' }} />
        <span className="page-title">Research Laboratory</span>
        <span className="page-subtitle">Genuine measured benchmarks only — no fabricated metrics</span>
        <span style={{ flex: 1 }} />
        <button className="chip" onClick={load} style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
          <RefreshCw size={12} /> Refresh
        </button>
      </div>

      <div className="page-body">
        {/* Integrity notice */}
        <div
          style={{
            display: 'flex',
            gap: 8,
            alignItems: 'flex-start',
            background: 'var(--review-dim)',
            border: '1px solid var(--review)',
            borderRadius: 'var(--radius)',
            padding: 'calc(var(--space) * 1.5)',
            marginBottom: 'calc(var(--space) * 3)',
            fontSize: '0.75rem',
            color: 'var(--review)',
          }}
        >
          <AlertTriangle size={14} style={{ flexShrink: 0, marginTop: 1 }} />
          <div>
            <strong>Research Integrity:</strong> This page shows only genuine measured results from{' '}
            <code style={{ fontFamily: 'var(--font-mono)', fontSize: '0.7rem' }}>results/*.json</code>{' '}
            files. Metrics marked <em>Not evaluated</em> have not been run. No synthetic or
            fabricated numbers are displayed. Gate D (independent domain evaluation) is required
            before reporting results as research contributions.
          </div>
        </div>

        {loading && (
          <div className="empty-state"><div className="spinner" /><p>Loading benchmark results…</p></div>
        )}

        {error && (
          <div style={{ color: 'var(--defect)', fontSize: '0.8rem', marginBottom: 16 }}>
            Error: {error}
          </div>
        )}

        {!loading && runs.length === 0 && (
          <div className="empty-state">
            <FlaskConical size={32} />
            <p>{note ?? 'No benchmark results found.'}</p>
            <p style={{ fontSize: '0.75rem', textAlign: 'center', maxWidth: 400 }}>
              Run the evaluation scripts (Phase 9) to generate results in the{' '}
              <code style={{ fontFamily: 'var(--font-mono)', fontSize: '0.7rem' }}>results/</code>{' '}
              directory. All metrics will appear here as genuine measurements.
            </p>
          </div>
        )}

        {!loading && runs.map(run => (
          <RunSection key={run.filename} run={run} />
        ))}

        {/* Gate status — updated from Phase 9 evaluation */}
        <div className="info-card" style={{ marginTop: 'calc(var(--space) * 2)' }}>
          <div className="info-card-title">Research Gate Status</div>
          <div className="health-row">
            <div className="health-dot ok" />
            <span>Gate A — Baseline: checkpoint + taxonomy verified</span>
            <span style={{ marginLeft: 'auto', color: 'var(--healthy)', fontSize: '0.7rem' }}>
              PASS — environment.json + model_benchmark.json
            </span>
          </div>
          <div className="health-row">
            <div className="health-dot warn" />
            <span>Gate B — Live MVP: continuous detections on real phone feed</span>
            <span style={{ marginLeft: 'auto', color: 'var(--review)', fontSize: '0.7rem' }}>
              PARTIAL — webcam verified; smartphone MJPEG unverified
            </span>
          </div>
          <div className="health-row">
            <div className="health-dot warn" />
            <span>Gate C — Compute: measured CPU budget with dashboard open</span>
            <span style={{ marginLeft: 'auto', color: 'var(--review)', fontSize: '0.7rem' }}>
              PARTIAL — headless verified; browser CPU unavailable
            </span>
          </div>
          <div className="health-row">
            <div className="health-dot offline" />
            <span>Gate D — Research: independent domain evaluation, calibration</span>
            <span style={{ marginLeft: 'auto', color: 'var(--muted)', fontSize: '0.7rem' }}>
              DEFERRED — no annotated PCB evaluation dataset
            </span>
          </div>
          <div className="health-row">
            <div className="health-dot warn" />
            <span>Gate E — Presentation: polished cockpit with authentic telemetry</span>
            <span style={{ marginLeft: 'auto', color: 'var(--review)', fontSize: '0.7rem' }}>
              PARTIAL — build verified; 30-min endurance test pending Phase 10
            </span>
          </div>
          <div style={{ fontSize: '0.65rem', color: 'var(--muted)', marginTop: 8 }}>
            Phase 9 preliminary evaluation 2026-11-27. Gate D deferred — no PCB ground-truth
            annotations available. Never claim phase completion based solely on code generation.
          </div>
        </div>
      </div>
    </div>
  )
}
