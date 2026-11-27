import { useEffect, useRef, useState } from 'react'
import type { LiveState, AppEvent } from '../types'

interface EventTimelineProps {
  liveState: LiveState | null
}

let _eventId = 0

function deriveEvent(ls: LiveState): AppEvent | null {
  if (ls.verdict === 'DEFECT_FOUND') {
    return { id: ++_eventId, timestamp: ls.frame_received_utc, kind: 'defect', message: `Defect detected — ${ls.detections.length} class(es)` }
  }
  if (ls.verdict === 'REVIEW_REQUIRED') {
    return { id: ++_eventId, timestamp: ls.frame_received_utc, kind: 'review', message: ls.verdict_reason }
  }
  return null
}

function formatTime(iso: string): string {
  try {
    const d = new Date(iso)
    return d.toLocaleTimeString('en', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false })
  } catch (_) {
    return iso.slice(11, 19) || '—'
  }
}

export function EventTimeline({ liveState }: EventTimelineProps) {
  const [events, setEvents] = useState<AppEvent[]>([])
  const prevVerdictRef = useRef<string | null>(null)
  const listRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!liveState) return
    if (liveState.verdict === prevVerdictRef.current) return
    prevVerdictRef.current = liveState.verdict

    const ev = deriveEvent(liveState)
    if (!ev) return

    setEvents(prev => {
      const next = [...prev, ev].slice(-40)
      return next
    })
  }, [liveState])

  // Auto-scroll to bottom
  useEffect(() => {
    if (listRef.current) {
      listRef.current.scrollTop = listRef.current.scrollHeight
    }
  }, [events])

  return (
    <div className="panel" style={{ flex: '0 0 auto' }}>
      <div className="panel-header">
        <span className="panel-title">Event Log</span>
        <span style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--muted)' }}>
          {events.length}
        </span>
      </div>

      <div
        ref={listRef}
        style={{
          maxHeight: 140,
          overflowY: 'auto',
          padding: '4px 8px',
        }}
      >
        {events.length === 0 ? (
          <div style={{ padding: '8px 4px', fontSize: 11, color: 'var(--dim)' }}>
            No events yet
          </div>
        ) : (
          [...events].reverse().map(ev => (
            <div key={ev.id} className="event-item">
              <span className="event-time">{formatTime(ev.timestamp)}</span>
              <span className={`event-msg ${ev.kind}`}>{ev.message}</span>
            </div>
          ))
        )}
      </div>
    </div>
  )
}
