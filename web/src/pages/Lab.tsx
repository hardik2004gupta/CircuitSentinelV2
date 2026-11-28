import { useEffect, useState } from 'react'
import {
  FlaskConical, RefreshCw, AlertTriangle, CheckCircle,
  Clock, AlertCircle, XCircle, Cpu, Database, Zap,
} from 'lucide-react'
import { api } from '../api/client'
import type { ResearchRun } from '../types'
import '../styles/secondary.css'

// ── Status system ────────────────────────────────────────────────────────

type ExpStatus = 'COMPLETED' | 'PRELIMINARY' | 'PARTIAL' | 'DEFERRED' | 'NOT_EVALUATED'

function parseStatus(s: string): ExpStatus {
  const u = (s ?? '').toUpperCase()
  if (u.startsWith('COMPLETED')) return 'COMPLETED'
  if (u.startsWith('PRELIMINARY')) return 'PRELIMINARY'
  if (u.startsWith('PARTIAL')) return 'PARTIAL'
  if (u.startsWith('DEFERRED')) return 'DEFERRED'
  return 'NOT_EVALUATED'
}

const STATUS_CFG: Record<ExpStatus, { color: string; bg: string; label: string; Icon: React.FC<{ size: number }> }> = {
  COMPLETED:     { color: 'var(--healthy)', bg: 'var(--healthy-dim,rgba(97,214,160,.12))',   label: 'COMPLETED',     Icon: CheckCircle },
  PRELIMINARY:   { color: 'var(--review)',  bg: 'var(--review-dim,rgba(244,184,92,.12))',    label: 'PRELIMINARY',   Icon: AlertCircle },
  PARTIAL:       { color: 'var(--review)',  bg: 'var(--review-dim,rgba(244,184,92,.12))',    label: 'PARTIAL',       Icon: AlertCircle },
  DEFERRED:      { color: 'var(--offline)', bg: 'rgba(156,163,175,.1)',                      label: 'DEFERRED',      Icon: Clock       },
  NOT_EVALUATED: { color: 'var(--offline)', bg: 'rgba(156,163,175,.1)',                      label: 'NOT EVALUATED', Icon: XCircle     },
}

// ── Shared primitives ────────────────────────────────────────────────────

function StatusBadge({ status }: { status: string }) {
  const s = parseStatus(status)
  const { color, bg, label, Icon } = STATUS_CFG[s]
  return (
    <span style={{
      display: 'inline-flex', alignItems: 'center', gap: 4,
      padding: '2px 8px', borderRadius: 3, fontSize: '0.6rem',
      fontFamily: 'var(--font-mono)', fontWeight: 700, letterSpacing: '0.08em',
      color, background: bg,
    }}>
      <Icon size={9} /> {label}
    </span>
  )
}

function ExpId({ id }: { id: string }) {
  return (
    <span style={{
      fontFamily: 'var(--font-mono)', fontSize: '0.7rem', fontWeight: 700,
      color: 'var(--accent)', background: 'rgba(232,91,53,.12)',
      padding: '2px 8px', borderRadius: 3,
    }}>
      {id}
    </span>
  )
}

function StatTile({ label, value, unit, dim }: { label: string; value?: string; unit?: string; dim?: boolean }) {
  return (
    <div style={{ padding: '12px 14px', background: 'var(--panel-raised)', borderRadius: 6, flex: 1, minWidth: 0 }}>
      <div style={{ fontSize: '0.58rem', fontFamily: 'var(--font-mono)', textTransform: 'uppercase', letterSpacing: '0.08em', color: 'var(--muted)', marginBottom: 5 }}>
        {label}
      </div>
      {dim || value == null ? (
        <div style={{ fontSize: '0.75rem', color: 'var(--offline)', fontStyle: 'italic' }}>Not evaluated</div>
      ) : (
        <div style={{ fontFamily: 'var(--font-display)', fontSize: '1.4rem', fontWeight: 700, color: 'var(--text)', lineHeight: 1 }}>
          {value}
          {unit && <span style={{ fontSize: '0.7rem', color: 'var(--muted)', marginLeft: 4 }}>{unit}</span>}
        </div>
      )}
    </div>
  )
}

function LimitNote({ text }: { text: string }) {
  return (
    <div style={{
      display: 'flex', gap: 6, alignItems: 'flex-start',
      fontSize: '0.67rem', color: 'var(--muted)', marginTop: 12,
      padding: '8px 10px', borderRadius: 4,
      borderLeft: '2px solid var(--line)', background: 'rgba(255,255,255,.02)',
    }}>
      <AlertTriangle size={11} style={{ flexShrink: 0, marginTop: 1, color: 'var(--review)' }} />
      {text}
    </div>
  )
}

function ExpCard({ id, name, status, children, limitation }: {
  id: string; name: string; status: string; children: React.ReactNode; limitation?: string
}) {
  return (
    <div style={{ background: 'var(--panel)', border: '1px solid var(--line)', borderRadius: 8, padding: '16px 20px' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 14, flexWrap: 'wrap' }}>
        <ExpId id={id} />
        <span style={{ fontFamily: 'var(--font-display)', fontSize: '0.85rem', fontWeight: 600, color: 'var(--text)', flex: 1, minWidth: 0 }}>
          {name}
        </span>
        <StatusBadge status={status} />
      </div>
      {children}
      {limitation && <LimitNote text={limitation} />}
    </div>
  )
}

function SectionLabel({ label }: { label: string }) {
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 10, margin: '24px 0 14px' }}>
      <div style={{ height: 1, flex: 1, background: 'var(--line)' }} />
      <span style={{ fontSize: '0.58rem', fontFamily: 'var(--font-mono)', textTransform: 'uppercase', letterSpacing: '0.12em', color: 'var(--muted)', whiteSpace: 'nowrap' }}>
        {label}
      </span>
      <div style={{ height: 1, flex: 1, background: 'var(--line)' }} />
    </div>
  )
}

// ── SVG horizontal bar chart ─────────────────────────────────────────────

interface BarEntry { label: string; value: number; tag?: string; accent?: boolean; faded?: boolean }

function HBarChart({ bars, unit, maxOverride }: { bars: BarEntry[]; unit: string; maxOverride?: number }) {
  const max = maxOverride ?? Math.max(...bars.map(b => b.value), 1)
  const ROW = 30, GAP = 8, LW = 148, CW = 160, VW = 80, W = LW + CW + VW
  const H = bars.length * (ROW + GAP) - GAP

  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" style={{ display: 'block', marginTop: 10 }}>
      {bars.map((b, i) => {
        const y = i * (ROW + GAP)
        const bw = Math.max(3, (b.value / max) * CW)
        const color = b.accent ? 'var(--accent)' : b.faded ? 'var(--muted)' : 'var(--healthy)'
        const opacity = b.faded ? 0.45 : 0.9
        return (
          <g key={b.label}>
            <text x={LW - 8} y={y + ROW / 2 + 4} textAnchor="end" fill="var(--muted)" fontSize="11" fontFamily="var(--font-ui, sans-serif)">{b.label}</text>
            <rect x={LW} y={y + 5} width={bw} height={ROW - 10} rx="2" fill={color} opacity={opacity} />
            <text x={LW + bw + 7} y={y + ROW / 2 + 4} fill={b.faded ? 'var(--muted)' : 'var(--text)'} fontSize="11" fontFamily="var(--font-mono, monospace)">
              {b.value}{unit}
            </text>
            {b.tag && (
              <text x={W} y={y + ROW / 2 + 4} textAnchor="end" fill="var(--accent)" fontSize="8" fontFamily="var(--font-mono, monospace)" fontWeight="700">{b.tag}</text>
            )}
          </g>
        )
      })}
    </svg>
  )
}

// ── Integrity banner ─────────────────────────────────────────────────────

function IntegrityBanner() {
  return (
    <div style={{
      display: 'flex', gap: 8, alignItems: 'flex-start',
      background: 'var(--review-dim,rgba(244,184,92,.1))', border: '1px solid var(--review)',
      borderRadius: 6, padding: '10px 14px', marginBottom: 20,
      fontSize: '0.72rem', color: 'var(--review)',
    }}>
      <AlertTriangle size={13} style={{ flexShrink: 0, marginTop: 1 }} />
      <div>
        <strong>Research Integrity:</strong> Only verified measurements from{' '}
        <code style={{ fontFamily: 'var(--font-mono)', fontSize: '0.65rem' }}>results/*.json</code> are shown.
        Metrics marked <em>Not evaluated</em> have not been run. No synthetic or fabricated numbers are displayed.
        Gate D (independent domain evaluation) is required before reporting results as academic contributions.
      </div>
    </div>
  )
}

// ── Summary strip ────────────────────────────────────────────────────────

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function SummaryStrip({ mvp }: { mvp: any }) {
  const exps = Object.values(mvp.experiments ?? {}) as Array<{ status: string }>
  const counts: Record<ExpStatus, number> = { COMPLETED: 0, PRELIMINARY: 0, PARTIAL: 0, DEFERRED: 0, NOT_EVALUATED: 0 }
  exps.forEach(e => { const s = parseStatus(e.status ?? ''); counts[s]++ })

  const pills: Array<{ label: string; count: number; color: string }> = [
    { label: 'Completed',   count: counts.COMPLETED,     color: 'var(--healthy)' },
    { label: 'Preliminary', count: counts.PRELIMINARY,   color: 'var(--review)'  },
    { label: 'Partial',     count: counts.PARTIAL,       color: 'var(--review)'  },
    { label: 'Deferred',    count: counts.DEFERRED,      color: 'var(--offline)' },
  ].filter(p => p.count > 0)

  return (
    <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 16, flexWrap: 'wrap' }}>
      <span style={{ fontSize: '0.72rem', color: 'var(--muted)', fontFamily: 'var(--font-mono)' }}>
        {exps.length} experiments
      </span>
      <span style={{ color: 'var(--line)' }}>·</span>
      {pills.map(p => (
        <span key={p.label} style={{ fontSize: '0.68rem', color: p.color, background: 'rgba(255,255,255,.04)', padding: '2px 8px', borderRadius: 3, fontFamily: 'var(--font-mono)' }}>
          {p.count} {p.label}
        </span>
      ))}
      <span style={{ marginLeft: 'auto', fontSize: '0.65rem', color: 'var(--muted)' }}>
        Measured {mvp.evaluation_date} · {mvp.hardware?.machine}
      </span>
    </div>
  )
}

// ── Hardware / Software card ─────────────────────────────────────────────

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function HardwareCard({ mvp }: { mvp: any }) {
  const [open, setOpen] = useState(false)
  const hw = mvp.hardware ?? {}
  const sw = mvp.software ?? {}
  const mo = mvp.model ?? {}

  return (
    <div style={{ background: 'var(--panel)', border: '1px solid var(--line)', borderRadius: 8, marginBottom: 4, overflow: 'hidden' }}>
      <button
        onClick={() => setOpen(o => !o)}
        style={{ width: '100%', display: 'flex', alignItems: 'center', gap: 8, padding: '10px 16px', background: 'none', border: 'none', cursor: 'pointer', textAlign: 'left' }}
      >
        <Cpu size={13} style={{ color: 'var(--accent)' }} />
        <span style={{ fontSize: '0.75rem', fontWeight: 600, color: 'var(--text)', flex: 1 }}>Hardware &amp; Software Profile</span>
        <span style={{ fontSize: '0.65rem', color: 'var(--muted)', fontFamily: 'var(--font-mono)' }}>
          {hw.cpu?.split('(')[0]?.trim() ?? '—'}
        </span>
        <span style={{ fontSize: '0.65rem', color: 'var(--muted)' }}>{open ? '▲' : '▼'}</span>
      </button>
      {open && (
        <div style={{ padding: '0 16px 14px', display: 'grid', gridTemplateColumns: 'repeat(3,1fr)', gap: '0 24px', borderTop: '1px solid var(--line)' }}>
          {[
            ['Machine', hw.machine],
            ['CPU', hw.cpu],
            ['RAM', `${hw.ram_gb} GB`],
            ['OS', hw.os],
            ['Baseline CPU', `${hw.baseline_sys_cpu_pct}%`],
          ].map(([k, v]) => (
            <div key={k} className="info-row" style={{ paddingTop: 8 }}>
              <span className="label">{k}</span>
              <span className="value">{v ?? '—'}</span>
            </div>
          ))}
          {[
            ['Python', sw.python],
            ['OpenVINO', sw.openvino],
            ['PyTorch', sw.torch],
            ['Ultralytics', sw.ultralytics],
            ['OpenCV', sw.opencv],
            ['Frontend', sw.react_vite],
          ].map(([k, v]) => (
            <div key={k} className="info-row" style={{ paddingTop: 8 }}>
              <span className="label">{k}</span>
              <span className="value">{v ?? '—'}</span>
            </div>
          ))}
          {[
            ['Model', mo.architecture],
            ['Parameters', mo.parameters?.toLocaleString()],
            ['Runtime', mo.runtime],
            ['Input size', `${mo.input_size} px`],
            ['Threads', `${mo.inference_threads}`],
            ['Classes', mo.classes?.length],
          ].map(([k, v]) => (
            <div key={k} className="info-row" style={{ paddingTop: 8 }}>
              <span className="label">{k}</span>
              <span className="value">{v ?? '—'}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

// ── Experiment cards ─────────────────────────────────────────────────────

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function E1Card({ exp }: { exp: any }) {
  if (!exp) return null
  const f = exp.findings ?? {}
  const lat = f.headless_latency_ms ?? {}
  return (
    <ExpCard id="E1" name="Model Latency Verification" status={exp.status}
      limitation={exp.limitation}>
      <div style={{ display: 'flex', gap: 8, marginBottom: 12, flexWrap: 'wrap' }}>
        <StatTile label="Mean latency" value={`${lat.mean}`} unit="ms" />
        <StatTile label="p95 latency" value={`${lat.p95}`} unit="ms" />
        <StatTile label="Model load" value={`${f.model_load_ms}`} unit="ms" />
      </div>
      <div style={{ display: 'flex', gap: 16, fontSize: '0.68rem', color: 'var(--muted)', flexWrap: 'wrap' }}>
        {f.checkpoint_sha256_verified && <span style={{ color: 'var(--healthy)' }}>✓ Checkpoint SHA-256</span>}
        {f.openvino_export_sha256_verified && <span style={{ color: 'var(--healthy)' }}>✓ OpenVINO export SHA-256</span>}
        {f.class_mapping_correct && <span style={{ color: 'var(--healthy)' }}>✓ Class mapping</span>}
      </div>
    </ExpCard>
  )
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function E4Card({ exp }: { exp: any }) {
  if (!exp) return null
  const p = exp.profiles ?? {}
  const bars: BarEntry[] = [
    { label: 'PyTorch 640px', value: p.pytorch_640?.mean_ms ?? 0, faded: true },
    { label: 'OV 320px', value: p.openvino_320?.mean_ms ?? 0 },
    { label: 'OV 416px ★', value: p.openvino_416?.mean_ms ?? 0, accent: true, tag: 'DEPLOYED' },
    { label: 'OV 640px', value: p.openvino_640?.mean_ms ?? 0 },
  ]
  return (
    <ExpCard id="E4" name="Resolution vs Latency" status={exp.status} limitation={exp.limitation}>
      <HBarChart bars={bars} unit=" ms" />
    </ExpCard>
  )
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function E7Card({ exp }: { exp: any }) {
  if (!exp) return null
  const cfgs = exp.configurations ?? {}
  const rows = [
    { id: 'A', label: 'Fixed 3 FPS', fps: cfgs.A_fixed_3fps?.inference_fps, cpu: cfgs.A_fixed_3fps?.sys_cpu_mean_pct, latency: cfgs.A_fixed_3fps?.latency_mean_ms, over: cfgs.A_fixed_3fps?.pct_over_50_cpu, ok: cfgs.A_fixed_3fps?.within_budget },
    { id: 'B', label: 'Fixed 5 FPS', fps: cfgs.B_fixed_5fps?.inference_fps, cpu: cfgs.B_fixed_5fps?.sys_cpu_mean_pct, latency: cfgs.B_fixed_5fps?.latency_mean_ms, over: cfgs.B_fixed_5fps?.pct_over_50_cpu, ok: cfgs.B_fixed_5fps?.within_budget },
    { id: 'C', label: 'Adaptive 3–5 FPS ★', fps: '3.0–5.0', cpu: cfgs.C_adaptive_3_5fps?.sys_cpu_mean_pct, latency: cfgs.C_adaptive_3_5fps?.latency_mean_ms, over: cfgs.C_adaptive_3_5fps?.pct_over_50_cpu, ok: cfgs.C_adaptive_3_5fps?.within_budget },
    { id: 'D', label: 'Adaptive + overload', fps: '0 (paused)', cpu: cfgs.D_adaptive_overload?.sys_cpu_mean_pct, latency: '—', over: cfgs.D_adaptive_overload?.pct_over_50_cpu, ok: false },
  ]
  return (
    <div style={{ background: 'var(--panel)', border: '1px solid var(--line)', borderRadius: 8, padding: '16px 20px' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 14, flexWrap: 'wrap' }}>
        <ExpId id="E7" />
        <span style={{ fontFamily: 'var(--font-display)', fontSize: '0.85rem', fontWeight: 600, color: 'var(--text)', flex: 1 }}>
          Adaptive Scheduling Comparison
        </span>
        <StatusBadge status={exp.status} />
      </div>
      <table className="data-table" style={{ marginBottom: 8 }}>
        <thead>
          <tr>
            <th>Config</th>
            <th>FPS</th>
            <th>CPU mean</th>
            <th>Latency mean</th>
            <th>% &gt;50% CPU</th>
            <th>Budget</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(r => (
            <tr key={r.id}>
              <td style={{ fontFamily: 'var(--font-mono)', fontSize: '0.68rem' }}>{r.label}</td>
              <td style={{ fontFamily: 'var(--font-mono)' }}>{r.fps ?? '—'}</td>
              <td style={{ fontFamily: 'var(--font-mono)' }}>{r.cpu != null ? `${r.cpu}%` : '—'}</td>
              <td style={{ fontFamily: 'var(--font-mono)' }}>{r.latency != null ? `${r.latency} ms` : r.latency}</td>
              <td style={{ fontFamily: 'var(--font-mono)', color: r.over === 0 ? 'var(--healthy)' : r.over > 50 ? 'var(--defect)' : 'var(--review)' }}>{r.over != null ? `${r.over}%` : '—'}</td>
              <td>
                {r.ok
                  ? <span style={{ color: 'var(--healthy)', fontSize: '0.7rem' }}>✓ PASS</span>
                  : <span style={{ color: 'var(--review)', fontSize: '0.7rem' }}>⚠ OVL</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <LimitNote text={exp.limitation} />
    </div>
  )
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function E8Card({ exp }: { exp: any }) {
  if (!exp) return null
  const oh = exp.overhead ?? {}
  const bars: BarEntry[] = [
    { label: 'Quality gate', value: oh.quality_latency_ms?.mean ?? 0 },
    { label: 'Temporal engine', value: oh.temporal_latency_ms?.mean ?? 0 },
    { label: 'Combined overhead', value: oh.total_overhead_ms?.mean ?? 0, accent: true },
  ]
  return (
    <ExpCard id="E8" name="Quality Gate Overhead" status={exp.status} limitation={exp.limitation}>
      <HBarChart bars={bars} unit=" ms" maxOverride={2} />
      <div style={{ display: 'flex', gap: 8, marginTop: 10, flexWrap: 'wrap' }}>
        {exp.rejection_verified?.dark_frame_rejected && <span style={{ fontSize: '0.65rem', color: 'var(--healthy)' }}>✓ Dark frame rejected</span>}
        {exp.rejection_verified?.blurry_frame_rejected && <span style={{ fontSize: '0.65rem', color: 'var(--healthy)' }}>✓ Blurry frame rejected</span>}
        {exp.rejection_verified?.rejected_frames_skip_inference && <span style={{ fontSize: '0.65rem', color: 'var(--healthy)' }}>✓ Skips inference</span>}
      </div>
    </ExpCard>
  )
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function E9Card({ exp }: { exp: any }) {
  if (!exp) return null
  const a = exp.config_A_headless ?? {}
  const b = exp.config_B_fastapi_idle ?? {}
  return (
    <ExpCard id="E9" name="Full Application Endurance" status={exp.status}>
      <div style={{ fontSize: '0.65rem', fontFamily: 'var(--font-mono)', textTransform: 'uppercase', letterSpacing: '0.07em', color: 'var(--muted)', marginBottom: 8 }}>
        Config A — Headless, 3 FPS
      </div>
      <div style={{ display: 'flex', gap: 8, marginBottom: 12, flexWrap: 'wrap' }}>
        <StatTile label="CPU mean" value={`${a.sys_cpu_mean_pct}`} unit="%" />
        <StatTile label="RAM" value={`${a.rss_mb}`} unit="MB" />
        <StatTile label="Latency" value={`${a.latency_mean_ms}`} unit="ms" />
      </div>
      <div style={{ fontSize: '0.65rem', fontFamily: 'var(--font-mono)', textTransform: 'uppercase', letterSpacing: '0.07em', color: 'var(--muted)', marginBottom: 8 }}>
        Config B — FastAPI Idle
      </div>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <StatTile label="Idle CPU" value={`${b.backend_cpu_pct_idle}`} unit="%" />
        <StatTile label="Idle RAM" value={`${b.backend_rss_mb}`} unit="MB" />
      </div>
      <div style={{ fontSize: '0.68rem', color: 'var(--muted)', marginTop: 10 }}>
        Config C (browser active) &amp; Config D (evidence saving) — {exp.config_C_with_frontend?.status?.split(' ')[0] ?? 'PENDING'}
      </div>
    </ExpCard>
  )
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function E3Card({ exp }: { exp: any }) {
  if (!exp) return null
  const lat = exp.quality_gate_latency_ms ?? {}
  const bars: BarEntry[] = [
    { label: 'Normal frame', value: lat.normal_frame?.mean ?? 0 },
    { label: 'Dark frame', value: lat.dark_frame?.mean ?? 0 },
    { label: 'Blurry frame', value: lat.uniform_frame_blur?.mean ?? 0 },
  ]
  return (
    <ExpCard id="E3" name="Optical Quality Gate" status={exp.status} limitation={exp.limitation}>
      <HBarChart bars={bars} unit=" ms" maxOverride={2} />
      <div style={{ display: 'flex', gap: 8, marginTop: 10, flexWrap: 'wrap' }}>
        {exp.flags_verified?.map((f: string) => (
          <span key={f} style={{ fontSize: '0.65rem', color: 'var(--healthy)' }}>✓ {f}</span>
        ))}
        {exp.within_target_ms_5 && <span style={{ fontSize: '0.65rem', color: 'var(--healthy)' }}>✓ &lt;5ms target</span>}
      </div>
    </ExpCard>
  )
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function E6Card({ exp }: { exp: any }) {
  if (!exp) return null
  const lat = exp.latency_ms ?? {}
  const beh = exp.behavioral_verification ?? {}
  return (
    <ExpCard id="E6" name="Temporal Consistency Engine" status={exp.status} limitation={exp.limitation}>
      <div style={{ display: 'flex', gap: 8, marginBottom: 12, flexWrap: 'wrap' }}>
        <StatTile label="Mean (no dets)" value={`${lat.no_detections?.mean}`} unit="ms" />
        <StatTile label="p95 (no dets)" value={`${lat.no_detections?.p95}`} unit="ms" />
        <StatTile label="Mean (w/ dets)" value={`${lat.with_detections?.mean}`} unit="ms" />
      </div>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        {beh.single_observation_not_confirmed && <span style={{ fontSize: '0.65rem', color: 'var(--healthy)' }}>✓ 1-of-3 not confirmed</span>}
        {beh.two_consecutive_observations_confirmed && <span style={{ fontSize: '0.65rem', color: 'var(--healthy)' }}>✓ 2-of-3 confirmed</span>}
        {beh.reset_clears_history && <span style={{ fontSize: '0.65rem', color: 'var(--healthy)' }}>✓ Reset clears history</span>}
      </div>
      {beh.unit_tests_pass && (
        <div style={{ marginTop: 8, fontSize: '0.68rem', color: 'var(--muted)' }}>
          Unit tests: <span style={{ color: 'var(--healthy)', fontFamily: 'var(--font-mono)' }}>{beh.unit_tests_pass}</span>
        </div>
      )}
    </ExpCard>
  )
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function DeferredCard({ id, name, exp }: { id: string; name: string; exp: any }) {
  return (
    <div style={{ background: 'var(--panel)', border: '1px solid var(--line)', borderRadius: 8, padding: '16px 20px', opacity: 0.75 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 10, flexWrap: 'wrap' }}>
        <ExpId id={id} />
        <span style={{ fontFamily: 'var(--font-display)', fontSize: '0.85rem', fontWeight: 600, color: 'var(--text)', flex: 1 }}>{name}</span>
        <StatusBadge status="DEFERRED" />
      </div>
      <div style={{ fontSize: '0.75rem', color: 'var(--muted)', lineHeight: 1.5 }}>
        {exp?.reason ?? exp?.description ?? '—'}
      </div>
      {exp?.note && (
        <div style={{ marginTop: 8, fontSize: '0.68rem', color: 'var(--offline)', fontFamily: 'var(--font-mono)' }}>
          {exp.note}
        </div>
      )}
    </div>
  )
}

// ── Testing card ─────────────────────────────────────────────────────────

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function TestResultsCard({ mvp }: { mvp: any }) {
  const bt = mvp.automated_testing?.backend_tests ?? {}
  const fe = mvp.automated_testing?.frontend ?? {}
  return (
    <div style={{ background: 'var(--panel)', border: '1px solid var(--line)', borderRadius: 8, padding: '16px 20px' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 14 }}>
        <Zap size={13} style={{ color: 'var(--accent)' }} />
        <span style={{ fontFamily: 'var(--font-display)', fontSize: '0.85rem', fontWeight: 600, color: 'var(--text)' }}>
          Automated Testing
        </span>
      </div>
      <div style={{ display: 'flex', gap: 8, marginBottom: 12 }}>
        <StatTile label="Backend tests" value={`${bt.passed}/${bt.total}`} />
        <StatTile label="Duration" value={`${bt.duration_s}`} unit="s" />
      </div>
      <div className="info-row">
        <span className="label">TypeScript</span>
        <span className="value" style={{ color: 'var(--healthy)' }}>{fe.typescript_check ?? '—'}</span>
      </div>
      <div className="info-row">
        <span className="label">Production build</span>
        <span className="value" style={{ color: 'var(--healthy)', fontSize: '0.65rem' }}>{fe.production_build ?? '—'}</span>
      </div>
      <div className="info-row">
        <span className="label">Backend run date</span>
        <span className="value">{bt.run_date ?? '—'}</span>
      </div>
    </div>
  )
}

// ── Gate status card ─────────────────────────────────────────────────────

function GateStatusCard() {
  const gates = [
    { dot: 'ok',      label: 'Gate A — Baseline',      note: 'PASS — checkpoint + taxonomy verified' },
    { dot: 'warn',    label: 'Gate B — Live MVP',       note: 'PARTIAL — smartphone MJPEG unverified' },
    { dot: 'warn',    label: 'Gate C — Compute',        note: 'PARTIAL — headless verified; browser CPU unavailable' },
    { dot: 'offline', label: 'Gate D — Research',       note: 'DEFERRED — no annotated PCB evaluation dataset' },
    { dot: 'warn',    label: 'Gate E — Presentation',   note: 'PARTIAL — build verified; endurance test pending' },
  ]
  return (
    <div style={{ background: 'var(--panel)', border: '1px solid var(--line)', borderRadius: 8, padding: '16px 20px' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 14 }}>
        <Database size={13} style={{ color: 'var(--accent)' }} />
        <span style={{ fontFamily: 'var(--font-display)', fontSize: '0.85rem', fontWeight: 600, color: 'var(--text)' }}>
          Research Gate Status
        </span>
      </div>
      {gates.map(g => (
        <div key={g.label} className="health-row">
          <div className={`health-dot ${g.dot}`} />
          <span style={{ flex: 1 }}>{g.label}</span>
          <span style={{
            color: g.dot === 'ok' ? 'var(--healthy)' : g.dot === 'offline' ? 'var(--offline)' : 'var(--review)',
            fontSize: '0.65rem', fontFamily: 'var(--font-mono)', textAlign: 'right',
          }}>
            {g.note}
          </span>
        </div>
      ))}
      <div style={{ fontSize: '0.62rem', color: 'var(--muted)', marginTop: 10 }}>
        Gate D deferred — no PCB ground-truth annotations available. Never claim phase completion
        based solely on code generation.
      </div>
    </div>
  )
}

// ── Fallback for unknown schemas ─────────────────────────────────────────

function FallbackRuns({ runs }: { runs: ResearchRun[] }) {
  return (
    <>
      {runs.map(r => (
        <div key={r.filename} style={{ background: 'var(--panel)', border: '1px solid var(--line)', borderRadius: 8, padding: '16px 20px', marginBottom: 12 }}>
          <div style={{ fontSize: '0.68rem', fontFamily: 'var(--font-mono)', color: 'var(--muted)', marginBottom: 8 }}>{r.filename}</div>
          <pre style={{ fontSize: '0.68rem', color: 'var(--text)', fontFamily: 'var(--font-mono)', overflowX: 'auto', margin: 0 }}>
            {JSON.stringify(r.data, null, 2)}
          </pre>
        </div>
      ))}
    </>
  )
}

// ── Page ─────────────────────────────────────────────────────────────────

export function LabPage() {
  const [runs, setRuns] = useState<ResearchRun[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const load = async () => {
    setLoading(true)
    setError(null)
    try {
      const result = await api.researchRuns()
      setRuns(result.runs)
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Failed to load research runs')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [])

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const mvp = runs.find(r => r.filename === 'mvp_evaluation.json')?.data as any
  const exps = mvp?.experiments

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
        <IntegrityBanner />

        {loading && <div className="empty-state"><div className="spinner" /><p>Loading benchmark results…</p></div>}
        {error && <div style={{ color: 'var(--defect)', fontSize: '0.8rem', marginBottom: 12 }}>Error: {error}</div>}

        {!loading && mvp && exps && (
          <>
            <SummaryStrip mvp={mvp} />
            <HardwareCard mvp={mvp} />

            <SectionLabel label="Performance Evaluation" />
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(340px,1fr))', gap: 12, marginBottom: 12 }}>
              <E1Card exp={exps.E1_model_verification} />
              <E4Card exp={exps.E4_resolution_roi} />
            </div>

            <E7Card exp={exps.E7_scheduling_comparison} />

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(340px,1fr))', gap: 12, marginTop: 12 }}>
              <E8Card exp={exps.E8_quality_gate_comparison} />
              <E9Card exp={exps.E9_complete_application_performance} />
            </div>

            <SectionLabel label="Reliability Framework" />
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(340px,1fr))', gap: 12 }}>
              <E3Card exp={exps.E3_optical_quality_verification} />
              <E6Card exp={exps.E6_temporal_consistency} />
            </div>

            <SectionLabel label="Deferred Experiments" />
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(340px,1fr))', gap: 12 }}>
              <DeferredCard id="E2" name="Cross-Dataset Transfer Evaluation" exp={exps.E2_cross_dataset} />
              <DeferredCard id="E5" name="Confidence Calibration Analysis" exp={exps.E5_confidence_calibration} />
            </div>

            <SectionLabel label="System Verification" />
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(340px,1fr))', gap: 12 }}>
              <TestResultsCard mvp={mvp} />
              <GateStatusCard />
            </div>
          </>
        )}

        {!loading && !mvp && runs.length > 0 && <FallbackRuns runs={runs} />}

        {!loading && runs.length === 0 && (
          <div className="empty-state">
            <FlaskConical size={32} />
            <p>No benchmark results found.</p>
            <p style={{ fontSize: '0.75rem', textAlign: 'center', maxWidth: 400 }}>
              Run the evaluation scripts to generate results in the{' '}
              <code style={{ fontFamily: 'var(--font-mono)', fontSize: '0.7rem' }}>results/</code>{' '}
              directory.
            </p>
          </div>
        )}
      </div>
    </div>
  )
}
