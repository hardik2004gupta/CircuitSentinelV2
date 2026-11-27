# API Contract — Circuit Sentinal V2

**Base URL:** `http://127.0.0.1:8000/api/v1`  
**Server:** FastAPI + Uvicorn (single worker, localhost only)  
**Interactive docs:** `http://127.0.0.1:8000/docs`  
**OpenAPI schema:** `http://127.0.0.1:8000/openapi.json`

---

## 1. Architecture Constraints

- Backend is a thin integration layer. No inference or persistence logic lives in `api.py`.
- One camera source, one inference worker, one SQLite database, one Uvicorn worker.
- Camera and inference workers start **only** when `POST /camera/connect` is called.
- Backend stays lightweight while idle (no camera URL, no active session).

---

## 2. Authentication

None. API is bound to `127.0.0.1:8000` only. Never expose externally.

---

## 3. CORS

Allowed origins: `http://localhost:5173` (Vite default) and `http://localhost:3000`.  
Configurable via `CORS_ALLOW_ORIGIN` environment variable.

---

## 4. System / Health

### GET /health

Returns current system health snapshot.

**Response `200`:**
```json
{
  "status": "ok | degraded",
  "model_ok": true,
  "db_ok": true,
  "camera_state": "NOT_CONNECTED | CONNECTING | CONNECTED | DISCONNECTED | ERROR",
  "session_state": "IDLE | INSPECTING | PAUSED | FINALIZED",
  "warnings": [],
  "started_at": "2026-11-27T10:00:00+00:00",
  "model_sha256": "4cd8dba8...",
  "app_version": "2.0.0"
}
```

---

## 5. Live Status

### GET /status/live

Latest inference result snapshot. Identical shape to WebSocket messages.

**Response `200`:** `LiveStateOut` (see §9 for shape).

### GET /status/telemetry

CPU, RAM, FPS telemetry snapshot.

**Response `200`:**
```json
{
  "sys_cpu_pct": 23.4,
  "rss_mb": 512.1,
  "inference_fps": 5.8,
  "last_latency_ms": 42.1,
  "scheduler_state": "NORMAL | PRESSURE | OVERLOADED | RECOVERING",
  "target_fps": 6.0,
  "camera_state": "CONNECTED",
  "session_state": "INSPECTING",
  "session_id": "uuid-...",
  "sampled_at": "2026-11-27T10:00:01+00:00"
}
```

---

## 6. Camera Control

### POST /camera/connect

Start camera capture and inference workers.

**Body:**
```json
{
  "url": "http://192.168.1.100:8080/video",
  "width": 1280,
  "height": 720,
  "fps": 15
}
```

**Responses:**
- `200`: connecting
- `409`: already connected (disconnect first)
- `422`: missing `url`

### DELETE /camera/connect

Disconnect camera and stop inference workers.

**Responses:**
- `200`: disconnected
- `404`: no camera connected

### POST /camera/inference/pause

Pause inference (frames still captured, detection suspended).

### POST /camera/inference/resume

Resume inference after pause.

### POST /camera/inference/confirm-framing

Confirm board framing is correct (required by quality gate).

### POST /camera/inference/clear-framing

Clear framing confirmation (triggers RECAPTURE_REQUIRED).

---

## 7. Session Lifecycle

### POST /sessions

Start a new inspection session.

**Body:**
```json
{
  "board_label": "PCB-001",
  "zone_id": "ZONE-A"
}
```

**Responses:**
- `201`: `SessionOut` (session created)
- `409`: session already active
- `503`: model unavailable

### GET /sessions?limit=50

List sessions, most recent first.

**Response:** `list[SessionOut]`

### GET /sessions/{session_id}

Get one session by ID.

### POST /sessions/{session_id}/pause

Pause the active session.

### POST /sessions/{session_id}/resume

Resume a paused session.

### POST /sessions/{session_id}/finish

Finalize (close) the active session.

### PATCH /sessions/{session_id}/disposition

Set operator disposition.

**Body:**
```json
{
  "disposition": "pending | confirmed_defect | operator_cleared | inconclusive",
  "notes": "optional string"
}
```

---

## 8. Evidence

### POST /evidence/save

Manually save the current frame as evidence.

**Body:**
```json
{ "zone_id": "ZONE-A" }
```

**Responses:**
- `201`: `{"evidence_id": "uuid-...", "status": "queued"}`
- `422`: no inference result / no active session
- `503`: evidence manager not initialised

### GET /evidence/{evidence_id}

Get one evidence record.

### GET /sessions/{session_id}/evidence?limit=50

List evidence records for a session.

---

## 9. MJPEG Streams

### GET /stream/raw

Raw camera frames as MJPEG (no annotations).  
`Content-Type: multipart/x-mixed-replace; boundary=frame`

### GET /stream/annotated

Annotated frames (bounding boxes drawn) as MJPEG.

---

## 10. WebSocket

### WS /ws/live

Bidirectional; receives `LiveStateOut` JSON on every result change (~5 Hz).  
Client can send any text to keep the connection alive (pings are discarded).

**LiveStateOut shape:**
```json
{
  "verdict": "UNAVAILABLE | RECAPTURE_REQUIRED | DEFECT_FOUND | REVIEW_REQUIRED | NO_DEFECT_OBSERVED",
  "verdict_reason": "string",
  "session_state": "IDLE | INSPECTING | PAUSED | FINALIZED",
  "detections": [
    {
      "class_id": 0,
      "class_name": "open_circuit",
      "x1": 100.0, "y1": 80.0, "x2": 200.0, "y2": 160.0,
      "confidence_raw": 0.72,
      "confidence_calibrated": null,
      "confirmed": true,
      "temporal_support": 3
    }
  ],
  "inference_fps": 5.8,
  "last_latency_ms": 42.1,
  "frame_id": 1024,
  "frame_received_utc": "2026-11-27T10:00:01+00:00",
  "inference_executed": true,
  "quality": {
    "brightness": 128.4,
    "blur_score": 215.3,
    "glare_fraction": 0.001,
    "framing_confirmed": true,
    "is_acceptable": true,
    "flags": [],
    "guidance": [],
    "quality_ms": 1.2
  },
  "timing": {
    "preprocess_ms": 2.1,
    "model_ms": 35.4,
    "postprocess_ms": 1.8,
    "total_ms": 39.3,
    "receipt_to_result_ms": 42.1
  },
  "camera_state": "CONNECTED",
  "session_id": "uuid-...",
  "source_generation": "gen-uuid-..."
}
```

---

## 11. Verdict Semantics

| Verdict | Meaning |
|---------|---------|
| `UNAVAILABLE` | No fresh frame; camera disconnected or stopped |
| `RECAPTURE_REQUIRED` | Quality or framing fails; operator must reposition |
| `DEFECT_FOUND` | Confirmed candidate exceeds reporting threshold |
| `REVIEW_REQUIRED` | Ambiguous evidence; provisional candidate |
| `NO_DEFECT_OBSERVED` | Quality valid, no candidate above threshold |

**Critical:** `NO_DEFECT_OBSERVED` ≠ certified defect-free board.  
The backend never certifies a board as passing.

---

## 12. Running the Server

```powershell
# From the project root with the venv activated:
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

One worker only. Never pass `--reload` in production.
