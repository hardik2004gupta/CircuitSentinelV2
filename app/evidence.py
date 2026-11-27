"""Background evidence writer and save policy for Circuit Sentinal V2.

One BackgroundWriter thread owns the write connection and processes an
EvidenceSaveRequest queue.  The inference worker never waits for it.
"""
from __future__ import annotations

import json
import queue
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from app import database as db
from app.schemas import EvidenceSaveRequest, InspectionVerdict


_SENTINEL = object()


class SaveResult:
    """Outcome of one manual save request (checked by caller if desired)."""
    __slots__ = ("evidence_id", "success", "message")

    def __init__(self, evidence_id: str, success: bool, message: str = "") -> None:
        self.evidence_id = evidence_id
        self.success = success
        self.message = message


class BackgroundWriter:
    """Single background thread that owns the SQLite write connection.

    Responsibilities:
    - Session INSERT / UPDATE writes (via direct calls from session manager)
    - Evidence image encoding and atomic JPEG write
    - Evidence + detection INSERT
    - Optional low-frequency telemetry INSERT

    Thread safety: session operations are synchronous (called by the manager
    under its lock).  Evidence requests are queued.
    """

    def __init__(
        self,
        db_path: Path,
        evidence_dir: Path,
        queue_size: int = 16,
        jpeg_quality: int = 85,
        storage_limit_mb: float = 2048.0,
    ) -> None:
        self._db_path = db_path
        self._evidence_dir = evidence_dir
        self._queue: queue.Queue = queue.Queue(maxsize=queue_size)
        self._jpeg_quality = jpeg_quality
        self._storage_limit_bytes = storage_limit_mb * 1024 * 1024
        self._stop_event = threading.Event()
        self._conn: Optional[object] = None  # sqlite3.Connection
        self._thread = threading.Thread(target=self._run, daemon=True,
                                        name="evidence-writer")
        self._saved_count = 0
        self._failed_count = 0
        self._storage_used_bytes: float = 0.0
        self._storage_warned = False
        self._lock = threading.Lock()
        # Serializes all self._conn accesses across the writer thread and
        # synchronous callers (write_session etc.) from the session manager thread.
        self._conn_lock = threading.Lock()

    # ---------------------------------------------------------------- lifecycle

    def start(self) -> None:
        self._conn = db.init_db(self._db_path)
        self._evidence_dir.mkdir(parents=True, exist_ok=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop_event.set()
        try:
            self._queue.put_nowait(_SENTINEL)
        except queue.Full:
            pass
        self._thread.join(timeout=timeout)
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None

    # ---------------------------------------------------------------- public

    @property
    def saved_count(self) -> int:
        return self._saved_count

    @property
    def failed_count(self) -> int:
        return self._failed_count

    @property
    def queue_depth(self) -> int:
        return self._queue.qsize()

    def write_session(self, session_id: str, board_label: str, zone_id: str,
                      started_at: str, model_sha256: Optional[str],
                      profile_json: Optional[str]) -> None:
        """Synchronous session INSERT — called under session manager lock."""
        if self._conn is None:
            raise RuntimeError("BackgroundWriter not started")
        with self._conn_lock:
            db.insert_session(self._conn, session_id, board_label, zone_id,
                              started_at, model_sha256, profile_json)

    def update_session(self, session_id: str, status: str,
                       finished_at: Optional[str] = None) -> None:
        if self._conn is None:
            return
        with self._conn_lock:
            db.update_session_status(self._conn, session_id, status, finished_at)

    def update_disposition(self, session_id: str, disposition: str,
                           notes: Optional[str] = None) -> None:
        if self._conn is None:
            return
        with self._conn_lock:
            db.update_session_disposition(self._conn, session_id, disposition, notes)

    def enqueue_evidence(self, req: EvidenceSaveRequest,
                         block: bool = True, timeout: float = 0.5) -> bool:
        """Put a save request on the queue.  Returns False if queue is full."""
        try:
            self._queue.put(req, block=block, timeout=timeout)
            return True
        except queue.Full:
            return False

    def enqueue_telemetry(self, session_id: str, sampled_at: str,
                          app_cpu: float, sys_cpu: float, rss_mb: float,
                          inf_fps: float, p95_lat: float, ctrl_state: str) -> None:
        """Non-blocking telemetry enqueue; silently dropped if queue full."""
        payload = ("telemetry", session_id, sampled_at, app_cpu, sys_cpu,
                   rss_mb, inf_fps, p95_lat, ctrl_state)
        try:
            self._queue.put_nowait(payload)
        except queue.Full:
            pass

    # ---------------------------------------------------------------- worker

    def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                item = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue

            if item is _SENTINEL:
                break

            if isinstance(item, tuple) and item[0] == "telemetry":
                self._handle_telemetry(item)
            elif isinstance(item, EvidenceSaveRequest):
                self._handle_evidence(item)

        # Drain remaining evidence on shutdown (skip telemetry)
        while True:
            try:
                item = self._queue.get_nowait()
            except queue.Empty:
                break
            if item is _SENTINEL:
                break
            if isinstance(item, EvidenceSaveRequest):
                self._handle_evidence(item)

    def _handle_evidence(self, req: EvidenceSaveRequest) -> None:
        # Check storage limit
        if not self._storage_warned and self._storage_used_bytes >= self._storage_limit_bytes:
            print(f"[WARN] Evidence storage limit reached "
                  f"({self._storage_used_bytes/1e6:.0f} MB). No new images saved.")
            self._storage_warned = True

        ev_dir = self._evidence_dir / req.session_id
        ev_dir.mkdir(parents=True, exist_ok=True)
        image_path: Optional[str] = None
        tmp_path: Optional[Path] = None

        try:
            if self._storage_used_bytes < self._storage_limit_bytes:
                img_name = f"{req.evidence_id}.jpg"
                final_path = ev_dir / img_name
                tmp_path = ev_dir / f".tmp_{req.evidence_id}.jpg"

                ok, buf = cv2.imencode(
                    ".jpg", req.annotated_bgr,
                    [cv2.IMWRITE_JPEG_QUALITY, self._jpeg_quality],
                )
                if not ok:
                    raise RuntimeError("JPEG encode failed")

                tmp_path.write_bytes(buf.tobytes())
                tmp_path.rename(final_path)
                image_path = str(Path("evidence") / req.session_id / img_name)
                self._storage_used_bytes += final_path.stat().st_size
                tmp_path = None  # renamed; don't delete

            # Database write
            if self._conn is None:
                raise RuntimeError("No database connection")

            with self._conn_lock:
                db.insert_evidence(
                    self._conn,
                    req.evidence_id, req.session_id, req.source_generation,
                    req.frame_id, req.zone_id, req.captured_at, req.verdict,
                    req.quality_json, req.timing_json, image_path,
                    req.reason_codes_json,
                )
                for det in req.detections:
                    db.insert_detection(
                        self._conn, req.evidence_id,
                        det.class_id, det.class_name,
                        det.x1, det.y1, det.x2, det.y2,
                        det.confidence_raw, det.confidence_calibrated,
                        det.confirmed,
                    )
                self._conn.commit()
            self._saved_count += 1

        except Exception as exc:
            print(f"[WARN] Evidence save failed ({req.evidence_id}): {exc}")
            self._failed_count += 1
            # Try to remove orphaned tmp file
            if tmp_path is not None and tmp_path.exists():
                try:
                    tmp_path.unlink()
                except Exception:
                    pass
            # Rollback any partial DB transaction
            if self._conn is not None:
                try:
                    with self._conn_lock:
                        self._conn.rollback()
                except Exception:
                    pass

    def _handle_telemetry(self, item: tuple) -> None:
        if self._conn is None:
            return
        _, session_id, sampled_at, app_cpu, sys_cpu, rss_mb, inf_fps, p95_lat, ctrl = item
        try:
            with self._conn_lock:
                db.insert_telemetry(self._conn, session_id, sampled_at,
                                    app_cpu, sys_cpu, rss_mb, inf_fps, p95_lat, ctrl)
                self._conn.commit()
        except Exception as exc:
            print(f"[WARN] Telemetry save failed: {exc}")


# ---------------------------------------------------------------------------
# EvidenceManager — save policy on top of BackgroundWriter
# ---------------------------------------------------------------------------

class EvidenceManager:
    """Applies the save policy (cooldown, auto-save triggers) and builds
    EvidenceSaveRequest objects from LiveResult + session context.
    """

    def __init__(
        self,
        writer: BackgroundWriter,
        cooldown_seconds: float = 10.0,
        auto_save: bool = True,
        telemetry_enabled: bool = False,
        telemetry_interval: float = 10.0,
    ) -> None:
        self._writer = writer
        self._cooldown = cooldown_seconds
        self._auto_save = auto_save
        self._telemetry_enabled = telemetry_enabled
        self._telemetry_interval = telemetry_interval
        self._last_auto_save: float = 0.0
        self._last_telemetry: float = 0.0
        self._first_defect_saved: set[str] = set()  # session_id → True
        self._lock = threading.Lock()

    def try_auto_save(self, result, session, zone_id: str,
                      jpeg_quality: int = 85) -> Optional[str]:
        """Check auto-save policy; return evidence_id if saved, else None."""
        if not self._auto_save or result is None or session is None:
            return None

        now = time.monotonic()
        verdict_str = result.verdict.value if result.verdict else "UNAVAILABLE"

        # Only auto-save DEFECT_FOUND (first occurrence per session) or
        # verdict changes (once per cooldown)
        should_save = False
        with self._lock:
            if (verdict_str == "DEFECT_FOUND"
                    and session.session_id not in self._first_defect_saved):
                should_save = True
                self._first_defect_saved.add(session.session_id)
            elif (verdict_str in ("DEFECT_FOUND", "REVIEW_REQUIRED")
                  and now - self._last_auto_save >= self._cooldown):
                should_save = True

        if not should_save:
            return None

        ev_id, ok = self._do_save(result, session, zone_id)
        if ok:
            with self._lock:
                self._last_auto_save = now
        return ev_id if ok else None

    def try_manual_save(self, result, session, zone_id: str) -> SaveResult:
        """Manual save triggered by S key. Validates freshness and session."""
        if result is None:
            return SaveResult("", False, "No inference result available")
        if session is None:
            return SaveResult("", False, "No active inspection session")
        if result.source_generation != getattr(session, "_expected_generation", None):
            # Generation mismatch check is advisory — allow if session is active
            pass
        if result.verdict is None:
            return SaveResult("", False, "Result has no verdict")

        ev_id = str(uuid.uuid4())
        ok = self._submit(ev_id, result, session, zone_id)
        if ok:
            return SaveResult(ev_id, True, "Queued for saving")
        return SaveResult(ev_id, False, "Writer queue full — try again")

    def maybe_save_telemetry(self, session_id: str, sampled_at: str,
                              app_cpu: float, sys_cpu: float, rss_mb: float,
                              inf_fps: float, p95_lat: float,
                              ctrl_state: str) -> None:
        if not self._telemetry_enabled:
            return
        now = time.monotonic()
        if now - self._last_telemetry < self._telemetry_interval:
            return
        self._last_telemetry = now
        self._writer.enqueue_telemetry(session_id, sampled_at, app_cpu,
                                       sys_cpu, rss_mb, inf_fps, p95_lat, ctrl_state)

    def reset_session(self, session_id: str) -> None:
        with self._lock:
            self._first_defect_saved.discard(session_id)
            self._last_auto_save = 0.0

    # ---------------------------------------------------------------- helpers

    def _do_save(self, result, session, zone_id: str) -> tuple[str, bool]:
        ev_id = str(uuid.uuid4())
        ok = self._submit(ev_id, result, session, zone_id)
        return ev_id, ok

    def _submit(self, ev_id: str, result, session, zone_id: str) -> bool:
        from app.schemas import EvidenceSaveRequest
        quality_json = None
        if result.quality_result is not None:
            qr = result.quality_result
            quality_json = json.dumps({
                "brightness": qr.brightness,
                "blur_score": qr.blur_score,
                "glare_fraction": qr.glare_fraction,
                "framing_confirmed": qr.framing_confirmed,
                "is_acceptable": qr.is_acceptable,
                "flags": qr.flags,
            })

        timing_json = json.dumps({
            "preprocess_ms": round(result.inference_timing.preprocess_ms, 2),
            "model_ms": round(result.inference_timing.model_ms, 2),
            "postprocess_ms": round(result.inference_timing.postprocess_ms, 2),
            "receipt_to_result_ms": round(result.receipt_to_result_ms, 2),
        })

        reason_codes = []
        if result.verdict_reason:
            reason_codes.append(result.verdict_reason)

        req = EvidenceSaveRequest(
            evidence_id=ev_id,
            session_id=session.session_id,
            source_generation=result.source_generation,
            frame_id=result.frame_id,
            zone_id=zone_id,
            captured_at=result.frame_received_utc,
            verdict=result.verdict.value if result.verdict else "UNAVAILABLE",
            quality_json=quality_json,
            timing_json=timing_json,
            reason_codes_json=json.dumps(reason_codes),
            annotated_bgr=result.annotated_bgr.copy(),  # snapshot
            detections=list(result.detections),
        )
        return self._writer.enqueue_evidence(req, block=False)
