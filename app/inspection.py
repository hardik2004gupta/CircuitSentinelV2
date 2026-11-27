"""Fixed-rate inference worker and result mailbox for the live pipeline.

Phase 3: set_target_fps / get_target_fps, pause_inference / resume_inference.
Phase 4: optional quality gate (ROI + optical quality), temporal consistency,
         inspection verdict, bounding-box remapping.

When quality_gate=None and temporal_tracker=None (defaults), behavior is
identical to Phase 3.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from typing import Optional

import cv2

from app.camera import FrameMailbox
from app.detector import PCBDetector
from app.schemas import (
    Detection, InferenceTiming, InspectionVerdict, LiveResult, PredictionResult,
)


class ResultMailbox:
    """Single-slot latest inference result. Thread-safe."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._result: Optional[LiveResult] = None

    def put(self, result: Optional[LiveResult]) -> None:
        with self._cond:
            self._result = result
            self._cond.notify_all()

    def get_latest(self) -> Optional[LiveResult]:
        with self._cond:
            return self._result

    def clear(self) -> None:
        with self._cond:
            self._result = None
            self._cond.notify_all()


class _RollingFPS:
    """Rolling FPS over a fixed time window using a bounded timestamp deque."""

    def __init__(self, window_seconds: float = 5.0) -> None:
        self._window = window_seconds
        self._times: deque[float] = deque()
        self._lock = threading.Lock()

    def record(self) -> None:
        now = time.monotonic()
        with self._lock:
            self._times.append(now)
            cutoff = now - self._window
            while self._times and self._times[0] < cutoff:
                self._times.popleft()

    def fps(self) -> float:
        with self._lock:
            if len(self._times) < 2:
                return 0.0
            span = self._times[-1] - self._times[0]
            return (len(self._times) - 1) / span if span > 0 else 0.0


def _draw_phase4_boxes(
    image_bgr: "cv2.typing.MatLike",
    detections: list[Detection],
    roi_px: Optional[tuple[int, int, int, int]],
    reporting_conf: float,
) -> "cv2.typing.MatLike":
    """Annotate full-frame image with Phase 4 detection boxes + ROI rectangle."""
    annotated = image_bgr.copy()
    _FONT = cv2.FONT_HERSHEY_SIMPLEX
    for det in detections:
        if det.confirmed and det.confidence_raw >= reporting_conf:
            color = (0, 0, 220)   # red — confirmed defect
        elif det.confidence_raw >= reporting_conf:
            color = (0, 165, 255)  # amber — provisional above threshold
        else:
            color = (180, 60, 0)   # dark blue — low-confidence candidate
        x1, y1, x2, y2 = int(det.x1), int(det.y1), int(det.x2), int(det.y2)
        cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)
        tag = "[C]" if det.confirmed else "[P]"
        label = f"{tag}{det.class_name} {det.confidence_raw:.2f}"
        (lw, lh), bl = cv2.getTextSize(label, _FONT, 0.45, 1)
        cv2.rectangle(annotated, (x1, y1 - lh - bl - 4), (x1 + lw, y1), color, -1)
        cv2.putText(annotated, label, (x1, y1 - bl - 2), _FONT, 0.45, (255, 255, 255), 1)
    if roi_px is not None:
        rx1, ry1, rx2, ry2 = roi_px
        cv2.rectangle(annotated, (rx1, ry1), (rx2, ry2), (0, 200, 100), 2)
    return annotated


class InferenceWorker:
    """Adaptive-rate inference loop: reads frames, optionally applies quality gate,
    runs PCBDetector on ROI, tracks temporal consistency, publishes LiveResult.

    Phase 3 path (quality_gate=None, temporal_tracker=None): behavior unchanged.
    Phase 4 path: ROI extraction → quality gate → inference → remap → temporal → verdict.
    """

    def __init__(
        self,
        detector: PCBDetector,
        frame_mailbox: FrameMailbox,
        result_mailbox: ResultMailbox,
        fps: float = 3.0,
        stale_frame_seconds: float = 2.0,
        quality_gate=None,         # Optional[QualityGate]
        temporal_tracker=None,     # Optional[TemporalTracker]
        quality_gate_enabled: bool = True,
        quality_gate_overridden: bool = False,
        reporting_conf: float = 0.30,
    ) -> None:
        self._detector = detector
        self._frame_mailbox = frame_mailbox
        self._result_mailbox = result_mailbox
        self._stale_frame_seconds = stale_frame_seconds
        self._quality_gate = quality_gate
        self._temporal_tracker = temporal_tracker
        self._quality_gate_enabled = quality_gate_enabled
        self._quality_gate_overridden = quality_gate_overridden
        self._reporting_conf = reporting_conf

        self._fps_lock = threading.Lock()
        self._target_fps: float = max(0.5, fps)

        self._pause_event = threading.Event()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._inf_fps = _RollingFPS()
        self._last_latency_ms: float = 0.0
        self._total_inferred = 0
        self._total_skipped = 0
        self._total_quality_rejected = 0

        self._framing_lock = threading.Lock()
        self._framing_confirmed = False
        self._valid_obs_count = 0

    # ---------------------------------------------------------------- control

    def set_target_fps(self, fps: float) -> None:
        with self._fps_lock:
            self._target_fps = max(0.5, fps)

    def get_target_fps(self) -> float:
        with self._fps_lock:
            return self._target_fps

    def pause_inference(self) -> None:
        self._pause_event.set()
        if self._temporal_tracker is not None:
            self._temporal_tracker.reset("scheduler_pause")

    def resume_inference(self) -> None:
        self._pause_event.clear()

    def confirm_framing(self) -> None:
        with self._framing_lock:
            self._framing_confirmed = True

    def clear_framing(self) -> None:
        with self._framing_lock:
            self._framing_confirmed = False
        if self._temporal_tracker is not None:
            self._temporal_tracker.reset("framing_cleared")

    def reset_temporal(self, reason: str = "new_pcb") -> None:
        """Reset temporal history (call when operator places a new PCB)."""
        with self._framing_lock:
            self._framing_confirmed = False
        if self._temporal_tracker is not None:
            self._temporal_tracker.reset(reason)
        self._valid_obs_count = 0

    # ---------------------------------------------------------------- metrics

    @property
    def inference_fps(self) -> float:
        return self._inf_fps.fps()

    @property
    def last_latency_ms(self) -> float:
        return self._last_latency_ms

    @property
    def stats(self) -> dict:
        return {
            "inference_fps": round(self._inf_fps.fps(), 1),
            "last_latency_ms": round(self._last_latency_ms, 1),
            "total_inferred": self._total_inferred,
            "total_skipped": self._total_skipped,
            "total_quality_rejected": self._total_quality_rejected,
        }

    # ---------------------------------------------------------------- lifecycle

    def start(self) -> None:
        self._stop_event.clear()
        self._pause_event.clear()
        self._thread = threading.Thread(
            target=self._run, daemon=True, name="inference-worker"
        )
        self._thread.start()

    def stop(self, timeout: float = 3.0) -> None:
        self._stop_event.set()
        self._pause_event.clear()
        if self._thread is not None:
            self._thread.join(timeout=timeout)

    # ---------------------------------------------------------------- run loop

    def _run(self) -> None:
        from app.reliability import compute_verdict  # deferred to avoid circular at load

        next_time = time.monotonic()
        last_frame_id: Optional[int] = None
        was_paused = False

        while not self._stop_event.is_set():

            # --- Pause handling ---
            if self._pause_event.is_set():
                self._stop_event.wait(timeout=0.05)
                was_paused = True
                continue

            if was_paused:
                next_time = time.monotonic()
                last_frame_id = None
                was_paused = False

            # --- Deadline wait ---
            with self._fps_lock:
                interval = 1.0 / max(0.5, self._target_fps)

            now = time.monotonic()
            wait = next_time - now
            if wait > 0:
                self._stop_event.wait(timeout=wait)
                if self._stop_event.is_set():
                    break
                if self._pause_event.is_set():
                    continue

            next_time = max(time.monotonic(), next_time + interval)

            # --- Frame acquisition ---
            frame = self._frame_mailbox.get_latest()

            if frame is None:
                self._stop_event.wait(timeout=0.05)
                continue

            if frame.frame_id == last_frame_id:
                self._total_skipped += 1
                continue

            age_ns = time.monotonic_ns() - frame.received_monotonic_ns
            if age_ns / 1e9 > self._stale_frame_seconds:
                self._result_mailbox.put(None)
                last_frame_id = frame.frame_id
                continue

            # --- Phase 4: ROI extraction + quality gate ---
            roi_px: Optional[tuple[int, int, int, int]] = None
            roi_crop: Optional[object] = None
            quality_result = None
            quality_ms: float = 0.0

            if self._quality_gate is not None:
                t_q = time.perf_counter()
                try:
                    roi_crop, roi_px = self._quality_gate.extract_roi(frame.image_bgr)
                except ValueError:
                    # Invalid ROI — publish RECAPTURE_REQUIRED
                    from app.schemas import QualityResult
                    quality_result = QualityResult(
                        brightness=0.0, blur_score=0.0, glare_fraction=0.0,
                        framing_confirmed=False, is_acceptable=False,
                        flags=["INVALID_ROI"], guidance=["Check ROI configuration"],
                        quality_ms=0.0,
                    )
                    quality_ms = (time.perf_counter() - t_q) * 1000
                    self._total_quality_rejected += 1
                    self._result_mailbox.put(self._make_recapture_result(
                        frame, roi_px, quality_result, quality_ms
                    ))
                    last_frame_id = frame.frame_id
                    continue

                quality_ms = (time.perf_counter() - t_q) * 1000

                with self._framing_lock:
                    framing = self._framing_confirmed

                quality_result = self._quality_gate.assess(roi_crop, framing)
                quality_ms += quality_result.quality_ms

                should_reject = (
                    self._quality_gate_enabled
                    and not self._quality_gate_overridden
                    and not quality_result.is_acceptable
                )
                if should_reject:
                    self._total_quality_rejected += 1
                    if self._temporal_tracker is not None:
                        self._temporal_tracker.reset("quality_failed")
                    self._result_mailbox.put(self._make_recapture_result(
                        frame, roi_px, quality_result, quality_ms
                    ))
                    last_frame_id = frame.frame_id
                    continue

            # --- Inference ---
            inference_image = roi_crop if roi_crop is not None else frame.image_bgr
            t_start = time.monotonic()
            try:
                result = self._detector.predict(inference_image)
                if roi_px is not None:
                    from app.quality import remap_detections
                    detections = remap_detections(
                        result.detections, roi_px, frame.width, frame.height
                    )
                else:
                    detections = result.detections
            except Exception:
                continue

            self._last_latency_ms = result.timing.total_ms if result.timing else 0.0

            # Generation guard
            if frame.source_generation != self._frame_mailbox.get_generation():
                continue
            if self._pause_event.is_set():
                continue

            # --- Phase 4: temporal tracking ---
            temporal_ms: float = 0.0
            if self._temporal_tracker is not None:
                t_tmp = time.perf_counter()
                track_image = roi_crop if roi_crop is not None else frame.image_bgr
                detections = self._temporal_tracker.update(
                    detections, track_image, frame.source_generation
                )
                temporal_ms = (time.perf_counter() - t_tmp) * 1000
                self._valid_obs_count = self._temporal_tracker.valid_obs_count

            # --- Phase 4: verdict ---
            verdict: Optional[InspectionVerdict] = None
            verdict_reason = ""
            if quality_result is not None:
                with self._framing_lock:
                    framing = self._framing_confirmed
                verdict, verdict_reason = compute_verdict(
                    camera_available=True,
                    scheduler_paused=False,
                    quality_result=quality_result,
                    detections=detections,
                    quality_gate_enabled=self._quality_gate_enabled,
                    quality_gate_overridden=self._quality_gate_overridden,
                    framing_confirmed=framing,
                    valid_obs_count=self._valid_obs_count,
                    reporting_conf=self._reporting_conf,
                )

            # --- Annotate ---
            if self._quality_gate is not None:
                annotated = _draw_phase4_boxes(
                    frame.image_bgr, detections, roi_px, self._reporting_conf
                )
            else:
                pred_for_annotation = PredictionResult(
                    image_width=frame.width,
                    image_height=frame.height,
                    detections=detections,
                )
                annotated = self._detector.annotate(frame.image_bgr, pred_for_annotation)

            receipt_to_result_ms = (time.monotonic_ns() - frame.received_monotonic_ns) / 1e6
            live = LiveResult(
                source_generation=frame.source_generation,
                frame_id=frame.frame_id,
                frame_received_monotonic_ns=frame.received_monotonic_ns,
                frame_received_utc=frame.received_utc,
                image_width=frame.width,
                image_height=frame.height,
                detections=detections,
                model_runtime=(
                    self._detector.model_info.runtime
                    if self._detector.model_info else "unknown"
                ),
                model_input_size=(
                    self._detector.model_info.input_size
                    if self._detector.model_info else 0
                ),
                inference_timing=result.timing or InferenceTiming(),
                receipt_to_result_ms=receipt_to_result_ms,
                annotated_bgr=annotated,
                roi_px=roi_px,
                quality_result=quality_result,
                verdict=verdict,
                verdict_reason=verdict_reason,
                inference_executed=True,
                quality_ms=quality_ms,
                temporal_ms=temporal_ms,
            )
            self._result_mailbox.put(live)
            self._inf_fps.record()
            self._total_inferred += 1
            last_frame_id = frame.frame_id

    def _make_recapture_result(
        self, frame, roi_px, quality_result, quality_ms: float
    ) -> LiveResult:
        """Build a LiveResult for a quality-rejected frame (no inference ran)."""
        annotated = frame.image_bgr.copy()
        if roi_px is not None:
            rx1, ry1, rx2, ry2 = roi_px
            cv2.rectangle(annotated, (rx1, ry1), (rx2, ry2), (0, 165, 255), 2)
        flags_str = "; ".join(quality_result.flags) if quality_result.flags else ""
        return LiveResult(
            source_generation=frame.source_generation,
            frame_id=frame.frame_id,
            frame_received_monotonic_ns=frame.received_monotonic_ns,
            frame_received_utc=frame.received_utc,
            image_width=frame.width,
            image_height=frame.height,
            detections=[],
            model_runtime=(
                self._detector.model_info.runtime
                if self._detector.model_info else "unknown"
            ),
            model_input_size=(
                self._detector.model_info.input_size
                if self._detector.model_info else 0
            ),
            inference_timing=InferenceTiming(),
            receipt_to_result_ms=0.0,
            annotated_bgr=annotated,
            roi_px=roi_px,
            quality_result=quality_result,
            verdict=InspectionVerdict.RECAPTURE_REQUIRED,
            verdict_reason=flags_str,
            inference_executed=False,
            quality_ms=quality_ms,
            temporal_ms=0.0,
        )


# ---------------------------------------------------------------------------
# Phase 5 — Inspection session lifecycle manager
# ---------------------------------------------------------------------------

import uuid as _uuid
import time as _time
from app.schemas import SessionRecord, SessionState, VALID_DISPOSITIONS


class InspectionSessionManager:
    """Manages the single active inspection session lifecycle.

    State machine (transitions are validated):
      IDLE  ->  INSPECTING  ->  PAUSED  ->  INSPECTING
                             |                |
                          FINALIZED      FINALIZED

    Thread-safe: all public methods may be called from any thread.
    """

    def __init__(
        self,
        writer,
        inference_worker,
        model_sha256: str = "",
        profile_json: str = "",
    ) -> None:
        self._writer = writer
        self._inference_worker = inference_worker
        self._model_sha256 = model_sha256 or None
        self._profile_json = profile_json or None
        self._lock = threading.Lock()
        self._session: Optional[SessionRecord] = None
        self._manual_pause = False

    def get_current_session(self) -> Optional[SessionRecord]:
        with self._lock:
            return self._session

    @property
    def is_active(self) -> bool:
        with self._lock:
            return (self._session is not None
                    and self._session.state == SessionState.INSPECTING)

    @property
    def is_paused_by_operator(self) -> bool:
        with self._lock:
            return self._manual_pause

    def start_session(self, board_label: str = "", zone_id: str = "ZONE-A") -> SessionRecord:
        """Create and persist a new INSPECTING session.

        Raises RuntimeError if a session is already active (INSPECTING or PAUSED).
        Auto-generates board_label as 'PCB-HHMMSS' when empty.
        """
        with self._lock:
            if (self._session is not None
                    and self._session.state in (SessionState.INSPECTING, SessionState.PAUSED)):
                raise RuntimeError(
                    f"Session already active: {self._session.session_id} "
                    f"({self._session.state.value})"
                )
            if not board_label:
                board_label = f"PCB-{_time.strftime('%H%M%S')}"
            session_id = str(_uuid.uuid4())
            started_at = _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime())
            rec = SessionRecord(
                session_id=session_id,
                board_label=board_label,
                zone_id=zone_id,
                started_at=started_at,
                state=SessionState.INSPECTING,
                model_sha256=self._model_sha256,
                profile_json=self._profile_json,
            )
            if self._writer is not None:
                self._writer.write_session(
                    session_id, board_label, zone_id, started_at,
                    self._model_sha256, self._profile_json,
                )
            self._session = rec
            self._manual_pause = False
        if self._inference_worker is not None:
            self._inference_worker.reset_temporal("new_session")
        return rec

    def pause_session(self) -> None:
        """Transition INSPECTING -> PAUSED (operator-initiated)."""
        with self._lock:
            if self._session is None or self._session.state != SessionState.INSPECTING:
                raise RuntimeError("No active INSPECTING session to pause")
            self._session.state = SessionState.PAUSED
            self._manual_pause = True
            if self._writer is not None:
                self._writer.update_session(self._session.session_id, "PAUSED")

    def resume_session(self) -> None:
        """Transition PAUSED -> INSPECTING (operator-initiated)."""
        with self._lock:
            if self._session is None or self._session.state != SessionState.PAUSED:
                raise RuntimeError("No PAUSED session to resume")
            self._session.state = SessionState.INSPECTING
            self._manual_pause = False
            if self._writer is not None:
                self._writer.update_session(self._session.session_id, "INSPECTING")

    def finish_session(self, disposition: str = "pending",
                       notes: str = "") -> Optional[SessionRecord]:
        """Finalize the active session (INSPECTING or PAUSED -> FINALIZED)."""
        if disposition not in VALID_DISPOSITIONS:
            raise ValueError(
                f"Invalid disposition '{disposition}'. "
                f"Valid: {sorted(VALID_DISPOSITIONS)}"
            )
        with self._lock:
            if self._session is None:
                return None
            if self._session.state not in (SessionState.INSPECTING, SessionState.PAUSED):
                raise RuntimeError(
                    f"Session {self._session.session_id} is already "
                    f"{self._session.state.value}"
                )
            finished_at = _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime())
            self._session.state = SessionState.FINALIZED
            self._session.finished_at = finished_at
            self._session.operator_disposition = disposition
            self._session.notes = notes or None
            self._manual_pause = False
            if self._writer is not None:
                self._writer.update_session(
                    self._session.session_id, "FINALIZED", finished_at
                )
                self._writer.update_disposition(
                    self._session.session_id, disposition,
                    notes if notes else None
                )
            rec = self._session
            self._session = None
            return rec
