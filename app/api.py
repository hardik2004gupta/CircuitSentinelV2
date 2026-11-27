"""FastAPI route handlers for Circuit Sentinal V2.

All routes are under /api/v1 (prefix added in main.py).
No inference or persistence logic lives here — this is a thin integration layer.
"""
from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import AsyncGenerator, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from app.runtime import AppRuntime
from app.schemas import (
    CameraConnectRequest,
    DispositionUpdateRequest,
    ErrorOut,
    EvidenceOut,
    LiveStateOut,
    ManualSaveRequest,
    QualityOut,
    ReviewOut,
    ReviewRequest,
    SessionOut,
    SessionStartRequest,
    SystemHealthOut,
    TelemetryOut,
    TimingOut,
    DetectionOut,
    VALID_DISPOSITIONS,
)

log = logging.getLogger("circuit_sentinel")
router = APIRouter()


# ---------------------------------------------------------------------------
# WebSocket manager
# ---------------------------------------------------------------------------

class WebSocketManager:
    """Tracks connected clients; broadcast sends a JSON dict to all of them."""

    def __init__(self) -> None:
        self._clients: list[WebSocket] = []

    def has_clients(self) -> bool:
        return bool(self._clients)

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._clients.append(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self._clients = [c for c in self._clients if c is not ws]

    async def broadcast(self, payload: dict) -> None:
        dead: list[WebSocket] = []
        for client in list(self._clients):
            try:
                await client.send_json(payload)
            except Exception:
                dead.append(client)
        for d in dead:
            self.disconnect(d)


ws_manager = WebSocketManager()


# ---------------------------------------------------------------------------
# Dependency
# ---------------------------------------------------------------------------

def get_runtime(request: Request) -> AppRuntime:
    return request.app.state.runtime


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _camera_state_str(rt: AppRuntime) -> str:
    if rt.capture is None:
        return "NOT_CONNECTED"
    return rt.capture.state.value


def _session_state_str(rt: AppRuntime) -> str:
    if rt.session_mgr is None:
        return "IDLE"
    sess = rt.session_mgr.get_current_session()
    if sess is None:
        return "IDLE"
    return sess.state.value


def _session_id(rt: AppRuntime) -> Optional[str]:
    if rt.session_mgr is None:
        return None
    sess = rt.session_mgr.get_current_session()
    return sess.session_id if sess else None


def build_live_state(rt: AppRuntime) -> LiveStateOut:
    result = rt.result_mailbox.get_latest() if rt.result_mailbox else None
    if result is None:
        return LiveStateOut(
            verdict="UNAVAILABLE",
            verdict_reason="No inference result",
            session_state=_session_state_str(rt),
            detections=[],
            inference_fps=0.0,
            last_latency_ms=0.0,
            frame_id=-1,
            frame_received_utc="",
            inference_executed=False,
            camera_state=_camera_state_str(rt),
            session_id=_session_id(rt),
        )

    dets = [
        DetectionOut(
            class_id=d.class_id,
            class_name=d.class_name,
            x1=d.x1, y1=d.y1, x2=d.x2, y2=d.y2,
            confidence_raw=d.confidence_raw,
            confidence_calibrated=d.confidence_calibrated,
            confirmed=d.confirmed,
            temporal_support=d.temporal_support,
        )
        for d in result.detections
    ]

    quality_out = None
    if result.quality_result is not None:
        qr = result.quality_result
        quality_out = QualityOut(
            brightness=qr.brightness,
            blur_score=qr.blur_score,
            glare_fraction=qr.glare_fraction,
            framing_confirmed=qr.framing_confirmed,
            is_acceptable=qr.is_acceptable,
            flags=qr.flags,
            guidance=qr.guidance,
            quality_ms=qr.quality_ms,
        )

    timing_out = None
    if result.inference_timing is not None:
        t = result.inference_timing
        timing_out = TimingOut(
            preprocess_ms=t.preprocess_ms,
            model_ms=t.model_ms,
            postprocess_ms=t.postprocess_ms,
            total_ms=t.total_ms,
            receipt_to_result_ms=result.receipt_to_result_ms,
        )

    fps = rt.inference_worker.inference_fps if rt.inference_worker else 0.0
    lat = rt.inference_worker.last_latency_ms if rt.inference_worker else 0.0

    return LiveStateOut(
        verdict=result.verdict.value if result.verdict else "UNAVAILABLE",
        verdict_reason=result.verdict_reason,
        session_state=_session_state_str(rt),
        detections=dets,
        inference_fps=round(fps, 2),
        last_latency_ms=round(lat, 1),
        frame_id=result.frame_id,
        frame_received_utc=result.frame_received_utc,
        inference_executed=result.inference_executed,
        quality=quality_out,
        timing=timing_out,
        camera_state=_camera_state_str(rt),
        session_id=_session_id(rt),
        source_generation=result.source_generation,
    )


# ---------------------------------------------------------------------------
# Health / status
# ---------------------------------------------------------------------------

@router.get("/health", response_model=SystemHealthOut, tags=["system"])
def get_health(rt: AppRuntime = Depends(get_runtime)):
    return SystemHealthOut(
        status="ok" if rt.model_ok else "degraded",
        model_ok=rt.model_ok,
        db_ok=rt.db_ok,
        camera_state=_camera_state_str(rt),
        session_state=_session_state_str(rt),
        warnings=rt.warnings,
        started_at=rt.started_at,
        model_sha256=rt.model_sha256,
    )


@router.get("/status/live", response_model=LiveStateOut, tags=["status"])
def get_live_state(rt: AppRuntime = Depends(get_runtime)):
    return build_live_state(rt)


@router.get("/status/telemetry", response_model=TelemetryOut, tags=["status"])
def get_telemetry(rt: AppRuntime = Depends(get_runtime)):
    sys_cpu = 0.0
    rss_mb = 0.0
    if rt.monitor is not None:
        sys_cpu = rt.monitor.sys_cpu
        rss_mb = rt.monitor.ram_mb

    sched_state = "UNKNOWN"
    target_fps = rt.settings.initial_detection_fps
    if rt.scheduler is not None:
        sched_state = rt.scheduler.state.value
        target_fps = rt.inference_worker.get_target_fps() if rt.inference_worker else target_fps

    fps = rt.inference_worker.inference_fps if rt.inference_worker else 0.0
    lat = rt.inference_worker.last_latency_ms if rt.inference_worker else 0.0

    return TelemetryOut(
        sys_cpu_pct=round(sys_cpu, 1),
        rss_mb=round(rss_mb, 1),
        inference_fps=round(fps, 2),
        last_latency_ms=round(lat, 1),
        scheduler_state=str(sched_state),
        target_fps=round(target_fps, 1),
        camera_state=_camera_state_str(rt),
        session_state=_session_state_str(rt),
        session_id=_session_id(rt),
        sampled_at=datetime.now(timezone.utc).isoformat(),
    )


# ---------------------------------------------------------------------------
# Camera control
# ---------------------------------------------------------------------------

@router.post("/camera/connect", status_code=200, tags=["camera"])
def camera_connect(body: CameraConnectRequest, rt: AppRuntime = Depends(get_runtime)):
    if rt.capture is not None:
        from app.camera import CameraState
        if rt.capture.state not in (CameraState.DISCONNECTED, CameraState.ERROR):
            raise HTTPException(409, "Camera already connected; disconnect first")
        rt.capture.stop(timeout=2.0)
        rt.capture = None

    from app.camera import CaptureWorker
    rt.capture = CaptureWorker(
        source=body.url,
        mailbox=rt.frame_mailbox,
        width=body.width,
        height=body.height,
        fps=body.fps,
    )
    rt.capture.start()

    # Start inference worker and scheduler if not already running
    if rt.inference_worker is not None:
        if rt.inference_worker._thread is None or not rt.inference_worker._thread.is_alive():
            rt.inference_worker.start()
    if rt.scheduler is not None:
        if rt.scheduler._thread is None or not rt.scheduler._thread.is_alive():
            rt.scheduler.start()

    return {"status": "connecting", "url": body.url}


@router.delete("/camera/connect", status_code=200, tags=["camera"])
def camera_disconnect(rt: AppRuntime = Depends(get_runtime)):
    if rt.capture is None:
        raise HTTPException(404, "No camera connected")
    rt.capture.stop(timeout=3.0)
    rt.capture = None
    rt.frame_mailbox.clear()
    if rt.inference_worker is not None:
        rt.inference_worker.reset_temporal()
    return {"status": "disconnected"}


@router.post("/camera/inference/pause", status_code=200, tags=["camera"])
def inference_pause(rt: AppRuntime = Depends(get_runtime)):
    if rt.inference_worker is None:
        raise HTTPException(503, "Inference worker not initialised")
    rt.inference_worker.pause_inference()
    return {"status": "paused"}


@router.post("/camera/inference/resume", status_code=200, tags=["camera"])
def inference_resume(rt: AppRuntime = Depends(get_runtime)):
    if rt.inference_worker is None:
        raise HTTPException(503, "Inference worker not initialised")
    rt.inference_worker.resume_inference()
    return {"status": "running"}


@router.post("/camera/inference/confirm-framing", status_code=200, tags=["camera"])
def confirm_framing(rt: AppRuntime = Depends(get_runtime)):
    if rt.inference_worker is None:
        raise HTTPException(503, "Inference worker not initialised")
    rt.inference_worker.confirm_framing()
    return {"status": "framing_confirmed"}


@router.post("/camera/inference/clear-framing", status_code=200, tags=["camera"])
def clear_framing(rt: AppRuntime = Depends(get_runtime)):
    if rt.inference_worker is None:
        raise HTTPException(503, "Inference worker not initialised")
    rt.inference_worker.clear_framing()
    return {"status": "framing_cleared"}


# ---------------------------------------------------------------------------
# Session lifecycle
# ---------------------------------------------------------------------------

@router.post("/sessions", response_model=SessionOut, status_code=201, tags=["sessions"])
def start_session(body: SessionStartRequest, rt: AppRuntime = Depends(get_runtime)):
    if rt.session_mgr is None:
        raise HTTPException(503, "Session manager not initialised (model unavailable)")
    try:
        sess = rt.session_mgr.start_session(
            board_label=body.board_label, zone_id=body.zone_id
        )
    except RuntimeError as exc:
        raise HTTPException(409, str(exc))
    rt.current_zone_id = body.zone_id
    if rt.evidence_mgr is not None:
        rt.evidence_mgr.reset_session(sess.session_id)
    return _session_to_out(sess)


@router.get("/sessions", response_model=list[SessionOut], tags=["sessions"])
def list_sessions(
    limit: int = 50,
    offset: int = 0,
    status: Optional[str] = None,
    board_label: Optional[str] = None,
    rt: AppRuntime = Depends(get_runtime),
):
    from app import database as db
    rows = db.list_session_rows(
        rt.settings.db_path,
        limit=limit,
        offset=offset,
        status=status or None,
        board_label=board_label or None,
    )
    return [_row_to_session_out(r) for r in rows]


@router.get("/sessions/{session_id}", response_model=SessionOut, tags=["sessions"])
def get_session(session_id: str, rt: AppRuntime = Depends(get_runtime)):
    from app import database as db
    row = db.get_session_row(rt.settings.db_path, session_id)
    if row is None:
        raise HTTPException(404, f"Session {session_id} not found")
    return _row_to_session_out(row)


@router.post("/sessions/{session_id}/pause", status_code=200, tags=["sessions"])
def pause_session(session_id: str, rt: AppRuntime = Depends(get_runtime)):
    _require_active_session(rt, session_id)
    try:
        rt.session_mgr.pause_session()
    except RuntimeError as exc:
        raise HTTPException(409, str(exc))
    return {"status": "paused"}


@router.post("/sessions/{session_id}/resume", status_code=200, tags=["sessions"])
def resume_session(session_id: str, rt: AppRuntime = Depends(get_runtime)):
    _require_active_session(rt, session_id)
    try:
        rt.session_mgr.resume_session()
    except RuntimeError as exc:
        raise HTTPException(409, str(exc))
    return {"status": "inspecting"}


@router.post("/sessions/{session_id}/finish", status_code=200, tags=["sessions"])
def finish_session(session_id: str, rt: AppRuntime = Depends(get_runtime)):
    _require_active_session(rt, session_id)
    try:
        rt.session_mgr.finish_session()
    except RuntimeError as exc:
        raise HTTPException(409, str(exc))
    return {"status": "finalized"}


@router.patch("/sessions/{session_id}/disposition", status_code=200, tags=["sessions"])
def update_disposition(
    session_id: str,
    body: DispositionUpdateRequest,
    rt: AppRuntime = Depends(get_runtime),
):
    if body.disposition not in VALID_DISPOSITIONS:
        raise HTTPException(422, f"disposition must be one of {sorted(VALID_DISPOSITIONS)}")
    if rt.writer is None:
        raise HTTPException(503, "Persistence not enabled")
    from app import database as db
    row = db.get_session_row(rt.settings.db_path, session_id)
    if row is None:
        raise HTTPException(404, f"Session {session_id} not found")
    rt.writer.update_disposition(session_id, body.disposition, body.notes)
    return {"status": "updated", "disposition": body.disposition}


# ---------------------------------------------------------------------------
# Evidence
# ---------------------------------------------------------------------------

@router.post("/evidence/save", status_code=201, tags=["evidence"])
def manual_save(body: ManualSaveRequest, rt: AppRuntime = Depends(get_runtime)):
    if rt.evidence_mgr is None:
        raise HTTPException(503, "Evidence manager not initialised")
    result = rt.result_mailbox.get_latest() if rt.result_mailbox else None
    sess = rt.session_mgr.get_current_session() if rt.session_mgr else None
    save_result = rt.evidence_mgr.try_manual_save(result, sess, body.zone_id or rt.current_zone_id)
    if not save_result.success:
        raise HTTPException(422, save_result.message)
    return {"evidence_id": save_result.evidence_id, "status": "queued"}


@router.get("/evidence/{evidence_id}", response_model=EvidenceOut, tags=["evidence"])
def get_evidence(evidence_id: str, rt: AppRuntime = Depends(get_runtime)):
    from app import database as db
    row = db.get_evidence_row(rt.settings.db_path, evidence_id)
    if row is None:
        raise HTTPException(404, f"Evidence {evidence_id} not found")
    return _row_to_evidence_out(row)


@router.get("/sessions/{session_id}/evidence", response_model=list[EvidenceOut], tags=["evidence"])
def list_session_evidence(session_id: str, limit: int = 50, rt: AppRuntime = Depends(get_runtime)):
    from app import database as db
    rows = db.list_evidence_rows(rt.settings.db_path, session_id=session_id, limit=limit)
    return [_row_to_evidence_out(r) for r in rows]


@router.get("/sessions/{session_id}/export", tags=["evidence"])
def export_session(session_id: str, format: str = "json", rt: AppRuntime = Depends(get_runtime)):
    from app import database as db
    row = db.get_session_row(rt.settings.db_path, session_id)
    if row is None:
        raise HTTPException(404, f"Session {session_id} not found")
    evidence_rows = db.list_evidence_rows(rt.settings.db_path, session_id=session_id, limit=5000)
    summary = db.get_session_summary(rt.settings.db_path, session_id)
    fname_stem = f"session_{session_id[:8]}"

    if format == "csv":
        buf = io.StringIO()
        fields = ["evidence_id", "captured_at", "verdict", "frame_id", "zone_id"]
        w = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        _formula_chars = ("=", "+", "-", "@", "\t", "\r")
        for ev in evidence_rows:
            row_data = {}
            for k in fields:
                v = str(ev.get(k, "") or "")
                # CSV formula injection protection: prefix with single quote if needed
                if v and v[0] in _formula_chars:
                    v = "'" + v
                row_data[k] = v
            w.writerow(row_data)
        content = buf.getvalue()
        return StreamingResponse(
            iter([content.encode()]),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{fname_stem}.csv"'},
        )

    payload = {
        "session": {k: row[k] for k in row.keys()},
        "summary": summary,
        "evidence": [{k: ev[k] for k in ev.keys()} for ev in evidence_rows],
    }
    return JSONResponse(
        content=payload,
        headers={"Content-Disposition": f'attachment; filename="{fname_stem}.json"'},
    )


@router.get("/evidence/{evidence_id}/image", tags=["evidence"])
def get_evidence_image(evidence_id: str, rt: AppRuntime = Depends(get_runtime)):
    from app import database as db
    row = db.get_evidence_row(rt.settings.db_path, evidence_id)
    if row is None:
        raise HTTPException(404, f"Evidence {evidence_id} not found")
    image_path = row.get("image_path")
    if not image_path:
        raise HTTPException(404, "No image saved for this evidence record")
    p = Path(image_path)
    if not p.is_file():
        raise HTTPException(404, "Image file not on disk")
    return FileResponse(p, media_type="image/jpeg")


@router.post("/evidence/{evidence_id}/reviews", status_code=201, tags=["evidence"])
def add_evidence_review(evidence_id: str, body: ReviewRequest, rt: AppRuntime = Depends(get_runtime)):
    from app import database as db
    row = db.get_evidence_row(rt.settings.db_path, evidence_id)
    if row is None:
        raise HTTPException(404, f"Evidence {evidence_id} not found")
    if body.disposition not in VALID_DISPOSITIONS:
        raise HTTPException(422, f"disposition must be one of {sorted(VALID_DISPOSITIONS)}")
    reviewed_at = datetime.now(timezone.utc).isoformat()
    db.add_review(rt.settings.db_path, evidence_id, body.disposition, reviewed_at, body.notes)
    return {"status": "added", "evidence_id": evidence_id, "reviewed_at": reviewed_at}


@router.get("/evidence/{evidence_id}/reviews", response_model=list[ReviewOut], tags=["evidence"])
def list_evidence_reviews(evidence_id: str, rt: AppRuntime = Depends(get_runtime)):
    from app import database as db
    return db.get_reviews(rt.settings.db_path, evidence_id)


# ---------------------------------------------------------------------------
# Research
# ---------------------------------------------------------------------------

@router.get("/research/runs", tags=["research"])
def list_research_runs(rt: AppRuntime = Depends(get_runtime)):
    results_dir = Path("results")
    if not results_dir.exists():
        return {"runs": [], "note": "No results directory found"}
    runs = []
    for f in sorted(results_dir.glob("*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            runs.append({"filename": f.name, "data": data})
        except Exception:
            pass
    return {"runs": runs, "count": len(runs)}


# ---------------------------------------------------------------------------
# System
# ---------------------------------------------------------------------------

@router.get("/system/storage", tags=["system"])
def get_storage(rt: AppRuntime = Depends(get_runtime)):
    db_path = rt.settings.db_path
    db_size = db_path.stat().st_size if db_path.is_file() else 0
    evidence_dir = rt.settings.evidence_dir
    ev_size = 0
    ev_count = 0
    if evidence_dir.exists():
        for f in evidence_dir.rglob("*"):
            if f.is_file():
                ev_size += f.stat().st_size
                if f.suffix.lower() == ".jpg":
                    ev_count += 1
    return {
        "db_size_bytes": db_size,
        "evidence_dir_size_bytes": ev_size,
        "evidence_count": ev_count,
        "db_path": str(db_path),
        "evidence_dir": str(evidence_dir),
    }


@router.patch("/system/settings", tags=["system"])
async def patch_settings(request: Request, rt: AppRuntime = Depends(get_runtime)):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(422, "Invalid JSON body")
    allowed = {"target_inference_fps", "preview_fps", "stale_frame_timeout_s", "cpu_target_pct"}
    updates: dict = {}
    for k, v in body.items():
        if k in allowed:
            try:
                setattr(rt.settings, k, type(getattr(rt.settings, k))(v))
                updates[k] = v
            except (AttributeError, TypeError, ValueError):
                pass
    if not updates:
        raise HTTPException(422, f"No valid settings provided. Allowed: {sorted(allowed)}")
    return {"updated": updates}


# ---------------------------------------------------------------------------
# MJPEG streams
# ---------------------------------------------------------------------------

@router.get("/stream/raw", tags=["stream"])
async def stream_raw(rt: AppRuntime = Depends(get_runtime)):
    return StreamingResponse(
        _mjpeg_generator(rt.raw_cache),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )


@router.get("/stream/annotated", tags=["stream"])
async def stream_annotated(rt: AppRuntime = Depends(get_runtime)):
    return StreamingResponse(
        _mjpeg_generator(rt.annotated_cache),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )


async def _mjpeg_generator(cache) -> AsyncGenerator[bytes, None]:
    last_frame_id = -1
    while True:
        await asyncio.sleep(0.1)
        frame_id, jpeg = cache.get()
        if jpeg is None or frame_id == last_frame_id:
            continue
        last_frame_id = frame_id
        yield (
            b"--frame\r\n"
            b"Content-Type: image/jpeg\r\n\r\n"
            + jpeg
            + b"\r\n"
        )


# ---------------------------------------------------------------------------
# WebSocket
# ---------------------------------------------------------------------------

@router.websocket("/ws/live")
async def ws_live(websocket: WebSocket):
    rt: AppRuntime = websocket.app.state.runtime
    await ws_manager.connect(websocket)
    try:
        # Send initial snapshot immediately on connect
        snapshot = build_live_state(rt)
        await websocket.send_json(snapshot.model_dump())
        # Keep alive by consuming (and discarding) any client pings
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        ws_manager.disconnect(websocket)


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------

def _require_active_session(rt: AppRuntime, session_id: str) -> None:
    if rt.session_mgr is None:
        raise HTTPException(503, "Session manager not initialised")
    sess = rt.session_mgr.get_current_session()
    if sess is None or sess.session_id != session_id:
        raise HTTPException(404, f"Session {session_id} is not the active session")


def _session_to_out(sess) -> SessionOut:
    return SessionOut(
        session_id=sess.session_id,
        board_label=sess.board_label,
        zone_id=sess.zone_id,
        started_at=sess.started_at,
        state=sess.state.value,
        model_sha256=sess.model_sha256,
        finished_at=sess.finished_at,
        operator_disposition=sess.operator_disposition,
        notes=sess.notes,
    )


def _row_to_session_out(row: dict) -> SessionOut:
    # DB schema uses 'id' as PK; API surface exposes it as 'session_id'
    return SessionOut(
        session_id=row.get("session_id") or row["id"],
        board_label=row.get("board_label", ""),
        zone_id=row.get("zone_id", ""),
        started_at=row.get("started_at", ""),
        state=row.get("status", "FINALIZED"),
        model_sha256=row.get("model_sha256"),
        finished_at=row.get("finished_at"),
        operator_disposition=row.get("operator_disposition", "pending"),
        notes=row.get("notes"),
    )


def _row_to_evidence_out(row: dict) -> EvidenceOut:
    # DB schema uses 'id' as PK for evidence table
    quality = None
    if row.get("quality_json"):
        try:
            quality = json.loads(row["quality_json"])
        except Exception:
            pass
    timing = None
    if row.get("timing_json"):
        try:
            timing = json.loads(row["timing_json"])
        except Exception:
            pass
    reason_codes = None
    if row.get("reason_codes_json"):
        try:
            reason_codes = json.loads(row["reason_codes_json"])
        except Exception:
            pass
    return EvidenceOut(
        evidence_id=row.get("evidence_id") or row["id"],
        session_id=row["session_id"],
        frame_id=row.get("frame_id", -1),
        zone_id=row.get("zone_id", ""),
        captured_at=row.get("captured_at", ""),
        verdict=row.get("verdict", ""),
        image_path=row.get("image_path"),
        quality=quality,
        timing=timing,
        reason_codes=reason_codes,
    )
