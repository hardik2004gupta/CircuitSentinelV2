import { useEffect, useState, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import { Clock, Search, Filter, Download } from 'lucide-react'
import { api } from '../api/client'
import type { SessionInfo } from '../types'
import '../styles/secondary.css'

type FilterStatus = 'all' | 'FINALIZED' | 'INSPECTING' | 'PAUSED'

function verdictClass(disp: string): string {
  if (disp === 'confirmed_defect') return 'defect'
  if (disp === 'operator_cleared') return 'ok'
  if (disp === 'inconclusive') return 'review'
  return 'unavail'
}

function verdictLabel(disp: string): string {
  const map: Record<string, string> = {
    pending: 'Pending',
    confirmed_defect: 'Defect',
    operator_cleared: 'Cleared',
    inconclusive: 'Inconclusive',
  }
  return map[disp] ?? disp
}

function formatTs(ts: string): string {
  if (!ts) return '—'
  try {
    return new Date(ts).toLocaleString(undefined, {
      month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
    })
  } catch {
    return ts
  }
}

function durationStr(start: string, end?: string | null): string {
  if (!start) return '—'
  const s = new Date(start).getTime()
  const e = end ? new Date(end).getTime() : Date.now()
  const ms = e - s
  if (isNaN(ms) || ms < 0) return '—'
  const secs = Math.floor(ms / 1000)
  if (secs < 60) return `${secs}s`
  return `${Math.floor(secs / 60)}m ${secs % 60}s`
}

const PAGE_SIZE = 20

export function HistoryPage() {
  const navigate = useNavigate()
  const [sessions, setSessions] = useState<SessionInfo[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState<FilterStatus>('all')
  const [page, setPage] = useState(0)
  const [hasMore, setHasMore] = useState(false)

  const fetchSessions = useCallback(async (p: number) => {
    setLoading(true)
    setError(null)
    try {
      const offset = p * PAGE_SIZE
      const params = new URLSearchParams({ limit: String(PAGE_SIZE + 1), offset: String(offset) })
      if (statusFilter !== 'all') params.set('status', statusFilter)
      if (search) params.set('board_label', search)
      const data = await api.listSessionsFiltered(params)
      setHasMore(data.length > PAGE_SIZE)
      setSessions(data.slice(0, PAGE_SIZE))
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Failed to load sessions')
    } finally {
      setLoading(false)
    }
  }, [statusFilter, search])

  useEffect(() => {
    setPage(0)
  }, [statusFilter, search])

  useEffect(() => {
    fetchSessions(page)
  }, [page, fetchSessions])

  return (
    <div className="page">
      <div className="page-header">
        <Clock size={16} style={{ color: 'var(--accent)' }} />
        <span className="page-title">Inspection History</span>
        <span className="page-subtitle">Past sessions and evidence records</span>
      </div>

      <div className="page-toolbar">
        <Search size={13} style={{ color: 'var(--muted)' }} />
        <input
          type="text"
          placeholder="Filter by board label…"
          value={search}
          onChange={e => setSearch(e.target.value)}
          style={{ width: 200 }}
        />
        <Filter size={13} style={{ color: 'var(--muted)', marginLeft: 8 }} />
        <select value={statusFilter} onChange={e => setStatusFilter(e.target.value as FilterStatus)}>
          <option value="all">All statuses</option>
          <option value="FINALIZED">Finalized</option>
          <option value="INSPECTING">In progress</option>
          <option value="PAUSED">Paused</option>
        </select>

        <span style={{ flex: 1 }} />
        <button
          className="chip"
          onClick={() => fetchSessions(page)}
          style={{ display: 'flex', alignItems: 'center', gap: 4 }}
        >
          Refresh
        </button>
      </div>

      <div className="page-body">
        {error && (
          <div style={{ color: 'var(--defect)', fontSize: '0.8rem', marginBottom: 16 }}>
            Error: {error}
          </div>
        )}

        {loading ? (
          <div className="empty-state">
            <div className="spinner" />
            <p>Loading sessions…</p>
          </div>
        ) : sessions.length === 0 ? (
          <div className="empty-state">
            <Clock size={32} />
            <p>No inspection sessions found.</p>
            <p style={{ fontSize: '0.75rem' }}>Start an inspection on the Live page to record sessions.</p>
          </div>
        ) : (
          <>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Session ID</th>
                  <th>Board Label</th>
                  <th>Zone</th>
                  <th>Started</th>
                  <th>Duration</th>
                  <th>Status</th>
                  <th>Disposition</th>
                  <th style={{ textAlign: 'right' }}>Export</th>
                </tr>
              </thead>
              <tbody>
                {sessions.map(s => (
                  <tr key={s.session_id} onClick={() => navigate(`/history/${s.session_id}`)}>
                    <td>
                      <span style={{ fontFamily: 'var(--font-mono)', fontSize: '0.65rem', color: 'var(--muted)' }}>
                        {s.session_id.slice(0, 8)}…
                      </span>
                    </td>
                    <td>{s.board_label || '—'}</td>
                    <td style={{ color: 'var(--muted)' }}>{s.zone_id}</td>
                    <td style={{ color: 'var(--muted)' }}>{formatTs(s.started_at)}</td>
                    <td style={{ fontFamily: 'var(--font-mono)', fontSize: '0.7rem' }}>
                      {durationStr(s.started_at, s.finished_at)}
                    </td>
                    <td>
                      <span className={`chip ${s.state === 'FINALIZED' ? '' : ''}`} style={{ fontSize: '0.65rem' }}>
                        {s.state}
                      </span>
                    </td>
                    <td>
                      <span className={`vbadge ${verdictClass(s.operator_disposition)}`}>
                        {verdictLabel(s.operator_disposition)}
                      </span>
                    </td>
                    <td style={{ textAlign: 'right' }} onClick={e => e.stopPropagation()}>
                      <a
                        href={`/api/v1/sessions/${s.session_id}/export?format=json`}
                        download
                        style={{ color: 'var(--muted)', display: 'inline-flex', alignItems: 'center', gap: 2 }}
                        title="Download JSON"
                      >
                        <Download size={12} />
                      </a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>

            <div className="pagination">
              <button onClick={() => setPage(p => p - 1)} disabled={page === 0}>← Prev</button>
              <span className="page-info">Page {page + 1}</span>
              <button onClick={() => setPage(p => p + 1)} disabled={!hasMore}>Next →</button>
            </div>
          </>
        )}
      </div>
    </div>
  )
}
