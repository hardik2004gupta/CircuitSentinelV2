import { useEffect, useState, useCallback } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { ArrowLeft, Download, Printer, X, Eye } from 'lucide-react'
import { api } from '../api/client'
import type { SessionInfo, EvidenceInfo, ReviewInfo, Disposition } from '../types'
import '../styles/secondary.css'
import '../styles/print.css'

function formatTs(ts: string): string {
  if (!ts) return '—'
  try { return new Date(ts).toLocaleString() }
  catch { return ts }
}

function verdictClass(v: string): string {
  if (v === 'DEFECT_FOUND') return 'defect'
  if (v === 'REVIEW_REQUIRED') return 'review'
  if (v === 'NO_DEFECT_OBSERVED') return 'ok'
  return 'unavail'
}

function dispositionClass(d: string): string {
  if (d === 'confirmed_defect') return 'defect'
  if (d === 'operator_cleared') return 'ok'
  if (d === 'inconclusive') return 'review'
  return 'unavail'
}

// ── Evidence Drawer ───────────────────────────────────────────────────────────

interface DrawerProps {
  evidenceId: string
  onClose: () => void
  onReviewSubmitted: () => void
}

function EvidenceDrawer({ evidenceId, onClose, onReviewSubmitted }: DrawerProps) {
  const [evidence, setEvidence] = useState<EvidenceInfo | null>(null)
  const [reviews, setReviews] = useState<ReviewInfo[]>([])
  const [disposition, setDisposition] = useState<Disposition>('pending')
  const [notes, setNotes] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [submitError, setSubmitError] = useState<string | null>(null)
  const imgUrl = api.evidenceImageUrl(evidenceId)

  useEffect(() => {
    api.getEvidence(evidenceId).then(setEvidence).catch(() => {})
    api.listReviews(evidenceId).then(setReviews).catch(() => {})
  }, [evidenceId])

  const handleSubmit = async () => {
    setSubmitting(true)
    setSubmitError(null)
    try {
      await api.addReview(evidenceId, disposition, notes || undefined)
      const updated = await api.listReviews(evidenceId)
      setReviews(updated)
      onReviewSubmitted()
    } catch (e: unknown) {
      setSubmitError(e instanceof Error ? e.message : 'Failed to submit review')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="drawer-overlay" onClick={onClose}>
      <div className="drawer" onClick={e => e.stopPropagation()} role="dialog" aria-modal>
        <div className="drawer-header">
          <span className="drawer-title">Evidence — {evidenceId.slice(0, 8)}…</span>
          <button onClick={onClose} className="btn" aria-label="Close drawer">
            <X size={14} />
          </button>
        </div>

        <div className="drawer-body">
          {/* Evidence image */}
          <img
            src={imgUrl}
            alt="Evidence capture"
            className="drawer-evidence-img"
            onError={e => { (e.target as HTMLImageElement).style.display = 'none' }}
          />

          {/* Metadata */}
          {evidence && (
            <div className="info-card" style={{ marginBottom: 16 }}>
              <div className="info-card-title">Frame Metadata</div>
              <div className="info-row">
                <span className="label">Verdict</span>
                <span className={`vbadge ${verdictClass(evidence.verdict)}`}>{evidence.verdict}</span>
              </div>
              <div className="info-row">
                <span className="label">Captured</span>
                <span className="value">{formatTs(evidence.captured_at)}</span>
              </div>
              <div className="info-row">
                <span className="label">Frame ID</span>
                <span className="value">{evidence.frame_id}</span>
              </div>
              <div className="info-row">
                <span className="label">Zone</span>
                <span className="value">{evidence.zone_id}</span>
              </div>
              {evidence.timing && (
                <div className="info-row">
                  <span className="label">Latency</span>
                  <span className="value">
                    {((evidence.timing as Record<string, number>).receipt_to_result_ms ?? 0).toFixed(1)} ms
                  </span>
                </div>
              )}
            </div>
          )}

          {/* Past reviews */}
          {reviews.length > 0 && (
            <div style={{ marginBottom: 16 }}>
              <div className="info-card-title" style={{ marginBottom: 8 }}>Review History</div>
              {reviews.map((r, i) => (
                <div key={i} className="info-row" style={{ flexDirection: 'column', alignItems: 'flex-start', gap: 2 }}>
                  <span className={`vbadge ${dispositionClass(r.disposition)}`}>{r.disposition}</span>
                  <span style={{ fontSize: '0.65rem', color: 'var(--muted)' }}>{formatTs(r.reviewed_at)}</span>
                  {r.notes && <span style={{ fontSize: '0.7rem', color: 'var(--text)' }}>{r.notes}</span>}
                </div>
              ))}
            </div>
          )}

          {/* Add review */}
          <div className="info-card-title" style={{ marginBottom: 8 }}>Add Operator Review</div>
          <div className="review-form">
            <div>
              <label htmlFor="ev-disp">Disposition</label>
              <select
                id="ev-disp"
                value={disposition}
                onChange={e => setDisposition(e.target.value as Disposition)}
              >
                <option value="pending">Pending</option>
                <option value="confirmed_defect">Confirmed Defect</option>
                <option value="operator_cleared">Operator Cleared</option>
                <option value="inconclusive">Inconclusive</option>
              </select>
            </div>
            <div>
              <label htmlFor="ev-notes">Notes (optional)</label>
              <textarea
                id="ev-notes"
                value={notes}
                onChange={e => setNotes(e.target.value)}
                placeholder="Inspection notes…"
              />
            </div>
            {submitError && (
              <span style={{ color: 'var(--defect)', fontSize: '0.7rem' }}>{submitError}</span>
            )}
            <button
              className="btn-submit"
              onClick={handleSubmit}
              disabled={submitting}
            >
              {submitting ? 'Submitting…' : 'Submit Review'}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

// ── Session Detail ────────────────────────────────────────────────────────────

export function SessionDetailPage() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const [session, setSession] = useState<SessionInfo | null>(null)
  const [evidence, setEvidence] = useState<EvidenceInfo[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selectedEvidence, setSelectedEvidence] = useState<string | null>(null)

  const [disposition, setDisposition] = useState<Disposition>('pending')
  const [notes, setNotes] = useState('')
  const [savingDisp, setSavingDisp] = useState(false)
  const [dispError, setDispError] = useState<string | null>(null)

  const load = useCallback(async () => {
    if (!id) return
    setLoading(true)
    setError(null)
    try {
      const [sess, evs] = await Promise.all([
        api.getSession(id),
        api.listEvidence(id),
      ])
      setSession(sess)
      setDisposition((sess.operator_disposition as Disposition) ?? 'pending')
      setNotes(sess.notes ?? '')
      setEvidence(evs)
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Failed to load session')
    } finally {
      setLoading(false)
    }
  }, [id])

  useEffect(() => { load() }, [load])

  const handleDispositionSave = async () => {
    if (!id) return
    setSavingDisp(true)
    setDispError(null)
    try {
      await api.updateDisposition(id, disposition, notes || undefined)
      const updated = await api.getSession(id)
      setSession(updated)
    } catch (e: unknown) {
      setDispError(e instanceof Error ? e.message : 'Failed to save disposition')
    } finally {
      setSavingDisp(false)
    }
  }

  if (loading) {
    return (
      <div className="page">
        <div className="page-body">
          <div className="empty-state"><div className="spinner" /><p>Loading session…</p></div>
        </div>
      </div>
    )
  }

  if (error || !session) {
    return (
      <div className="page">
        <div className="page-body">
          <div className="empty-state">
            <p style={{ color: 'var(--defect)' }}>{error ?? 'Session not found'}</p>
            <button className="chip" onClick={() => navigate('/history')}>← Back to History</button>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="page">
      {/* Header */}
      <div className="page-header">
        <button className="btn" onClick={() => navigate('/history')} style={{ padding: '4px 6px' }}>
          <ArrowLeft size={14} />
        </button>
        <div>
          <div className="page-title">{session.board_label}</div>
          <div className="page-subtitle" style={{ fontFamily: 'var(--font-mono)', fontSize: '0.65rem' }}>
            {session.session_id}
          </div>
        </div>
        <span style={{ flex: 1 }} />
        <a
          href={api.exportSession(session.session_id, 'json')}
          download
          className="chip"
          style={{ display: 'flex', alignItems: 'center', gap: 4, textDecoration: 'none', color: 'inherit' }}
        >
          <Download size={12} /> JSON
        </a>
        <a
          href={api.exportSession(session.session_id, 'csv')}
          download
          className="chip"
          style={{ display: 'flex', alignItems: 'center', gap: 4, textDecoration: 'none', color: 'inherit' }}
        >
          <Download size={12} /> CSV
        </a>
        <button
          className="chip"
          onClick={() => window.print()}
          style={{ display: 'flex', alignItems: 'center', gap: 4 }}
        >
          <Printer size={12} /> Print / PDF
        </button>
      </div>

      <div className="page-body">
        <div className="detail-layout">
          {/* Left — evidence grid */}
          <div>
            {/* Session metadata */}
            <div className="info-card">
              <div className="info-card-title">Session Overview</div>
              <div className="info-row"><span className="label">Status</span><span className="value">{session.state}</span></div>
              <div className="info-row"><span className="label">Zone</span><span className="value">{session.zone_id}</span></div>
              <div className="info-row"><span className="label">Started</span><span className="value">{formatTs(session.started_at)}</span></div>
              {session.finished_at && (
                <div className="info-row"><span className="label">Finished</span><span className="value">{formatTs(session.finished_at)}</span></div>
              )}
              <div className="info-row"><span className="label">Evidence Captures</span><span className="value">{evidence.length}</span></div>
              <div className="info-row">
                <span className="label">Model SHA-256</span>
                <span className="value" style={{ wordBreak: 'break-all', fontSize: '0.6rem' }}>
                  {session.model_sha256 ? session.model_sha256.slice(0, 16) + '…' : 'N/A'}
                </span>
              </div>
            </div>

            {/* Evidence grid */}
            <div className="info-card-title" style={{ marginBottom: 12 }}>
              Evidence Captures ({evidence.length})
            </div>
            {evidence.length === 0 ? (
              <div className="empty-state" style={{ padding: '32px 0' }}>
                <Eye size={24} />
                <p>No evidence captures in this session.</p>
              </div>
            ) : (
              <div className="evidence-grid">
                {evidence.map(ev => (
                  <div
                    key={ev.evidence_id}
                    className="evidence-card"
                    onClick={() => setSelectedEvidence(ev.evidence_id)}
                    tabIndex={0}
                    onKeyDown={e => e.key === 'Enter' && setSelectedEvidence(ev.evidence_id)}
                    role="button"
                    aria-label={`Evidence ${ev.verdict} at ${formatTs(ev.captured_at)}`}
                  >
                    <img
                      src={api.evidenceImageUrl(ev.evidence_id)}
                      alt="Evidence"
                      className="evidence-card-img"
                      loading="lazy"
                      onError={e => {
                        const el = e.target as HTMLImageElement
                        el.style.display = 'none'
                        el.nextElementSibling?.removeAttribute('style')
                      }}
                    />
                    <div className="evidence-card-img-placeholder" style={{ display: 'none' }}>
                      No image
                    </div>
                    <div className="evidence-card-meta">
                      <div className={`evidence-card-verdict vbadge ${verdictClass(ev.verdict)}`} style={{ display: 'inline-flex' }}>
                        {ev.verdict.replace(/_/g, ' ')}
                      </div>
                      <div className="evidence-card-time">{formatTs(ev.captured_at)}</div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Right — disposition form */}
          <div>
            <div className="info-card">
              <div className="info-card-title">Operator Disposition</div>
              <div className="review-form">
                <div>
                  <label htmlFor="sess-disp">Disposition</label>
                  <select
                    id="sess-disp"
                    value={disposition}
                    onChange={e => setDisposition(e.target.value as Disposition)}
                  >
                    <option value="pending">Pending</option>
                    <option value="confirmed_defect">Confirmed Defect</option>
                    <option value="operator_cleared">Operator Cleared</option>
                    <option value="inconclusive">Inconclusive</option>
                  </select>
                </div>
                <div>
                  <label htmlFor="sess-notes">Notes</label>
                  <textarea
                    id="sess-notes"
                    value={notes}
                    onChange={e => setNotes(e.target.value)}
                    placeholder="Operator notes…"
                  />
                </div>
                {dispError && (
                  <span style={{ color: 'var(--defect)', fontSize: '0.7rem' }}>{dispError}</span>
                )}
                <button
                  className="btn-submit"
                  onClick={handleDispositionSave}
                  disabled={savingDisp}
                >
                  {savingDisp ? 'Saving…' : 'Save Disposition'}
                </button>
              </div>

              <div style={{ marginTop: 16, padding: '8px 0', borderTop: '1px solid var(--line)', fontSize: '0.65rem', color: 'var(--muted)' }}>
                NO_DEFECT_OBSERVED ≠ certified defect-free. Operator disposition is recorded independently with timestamp.
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Evidence drawer */}
      {selectedEvidence && (
        <EvidenceDrawer
          evidenceId={selectedEvidence}
          onClose={() => setSelectedEvidence(null)}
          onReviewSubmitted={load}
        />
      )}

      {/* Print report (hidden on screen, shown when printing) */}
      <div className="print-report">
        <div className="print-header">
          <div>
            <h1 className="print-title">Circuit Sentinal V2 — Inspection Report</h1>
            <p style={{ fontSize: '10pt', color: '#555' }}>
              Board: {session.board_label} | Zone: {session.zone_id}
            </p>
          </div>
          <div className="print-meta">
            <div>Session: {session.session_id}</div>
            <div>Started: {formatTs(session.started_at)}</div>
            {session.finished_at && <div>Finished: {formatTs(session.finished_at)}</div>}
            <div>Generated: {new Date().toLocaleString()}</div>
          </div>
        </div>

        <div className="print-section-title">Session Summary</div>
        <table>
          <tbody>
            <tr><td><b>Status</b></td><td>{session.state}</td></tr>
            <tr><td><b>Disposition</b></td><td>{session.operator_disposition}</td></tr>
            <tr><td><b>Evidence Count</b></td><td>{evidence.length}</td></tr>
            {session.model_sha256 && <tr><td><b>Model SHA-256</b></td><td style={{ fontFamily: 'monospace', fontSize: '8pt' }}>{session.model_sha256}</td></tr>}
          </tbody>
        </table>

        <div className="print-section-title">Evidence Captures</div>
        <table>
          <thead>
            <tr><th>Captured At</th><th>Verdict</th><th>Frame ID</th><th>Zone</th></tr>
          </thead>
          <tbody>
            {evidence.map(ev => (
              <tr key={ev.evidence_id}>
                <td>{formatTs(ev.captured_at)}</td>
                <td>{ev.verdict}</td>
                <td>{ev.frame_id}</td>
                <td>{ev.zone_id}</td>
              </tr>
            ))}
          </tbody>
        </table>

        <div className="print-disclaimer">
          <strong>IMPORTANT:</strong> NO_DEFECT_OBSERVED does not certify that the board is defect-free.
          This report reflects inspection results under the conditions present at time of capture.
          Operator disposition is recorded independently and does not substitute for a full quality audit.
          Model: {session.model_sha256 ? session.model_sha256.slice(0, 16) + '…' : 'unknown'}
        </div>
      </div>
    </div>
  )
}
