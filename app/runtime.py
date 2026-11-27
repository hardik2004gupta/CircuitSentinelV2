"""Shared application runtime state for the FastAPI backend.

One AppRuntime is created at startup and stored in app.state.runtime.
Every request handler receives it via a FastAPI dependency.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

import cv2

from app.camera import CameraState, CaptureWorker, FrameMailbox
from app.config import Settings
from app.detector import PCBDetector
from app.evidence import BackgroundWriter, EvidenceManager
from app.inspection import InferenceWorker, InspectionSessionManager, ResultMailbox
from app.quality import QualityGate
from app.reliability import TemporalTracker
from app.scheduler import AdaptiveScheduler, SystemMonitor


class StreamCache:
    """Encodes one frame into JPEG once and caches the bytes for all subscribers.

    Thread-safe; update() is called from an asyncio task via run_in_executor.
    get() is called from MJPEG streaming generators.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jpeg: Optional[bytes] = None
        self._frame_id: int = -1

    def update(self, frame_id: int, jpeg_bytes: bytes) -> None:
        with self._lock:
            if frame_id != self._frame_id:
                self._jpeg = jpeg_bytes
                self._frame_id = frame_id

    def get(self) -> tuple[int, Optional[bytes]]:
        with self._lock:
            return self._frame_id, self._jpeg


def _encode_jpeg(image, quality: int) -> Optional[bytes]:
    """Encode a BGR image as JPEG bytes; returns None on failure."""
    ok, buf = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    return buf.tobytes() if ok else None


class AppRuntime:
    """Single shared state container; created once during FastAPI lifespan startup."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

        # Mailboxes (always present)
        self.frame_mailbox = FrameMailbox()
        self.result_mailbox = ResultMailbox()

        # Components (populated during startup)
        self.detector: Optional[PCBDetector] = None
        self.capture: Optional[CaptureWorker] = None
        self.inference_worker: Optional[InferenceWorker] = None
        self.scheduler: Optional[AdaptiveScheduler] = None
        self.monitor: Optional[SystemMonitor] = None
        self.writer: Optional[BackgroundWriter] = None
        self.evidence_mgr: Optional[EvidenceManager] = None
        self.session_mgr: Optional[InspectionSessionManager] = None

        # Status
        self.model_sha256: str = ""
        self.model_ok: bool = False
        self.db_ok: bool = False
        self.started_at: str = ""
        self.warnings: list[str] = []

        # Stream caches for MJPEG subscribers
        self.raw_cache = StreamCache()
        self.annotated_cache = StreamCache()

        # Current zone (used by auto-save loop)
        self.current_zone_id: str = "ZONE-A"

        # Shut-down flag for background tasks
        self._running = True

    @property
    def running(self) -> bool:
        return self._running

    def shutdown(self) -> None:
        """Stop all workers and release resources."""
        self._running = False

        if self.inference_worker is not None:
            self.inference_worker.stop(timeout=3.0)

        if self.scheduler is not None:
            self.scheduler.stop()

        if self.capture is not None:
            self.capture.stop(timeout=3.0)

        if self.writer is not None:
            self.writer.stop(timeout=5.0)


def build_runtime(settings: Settings) -> AppRuntime:
    """Construct and initialise the AppRuntime during FastAPI lifespan startup.

    Camera and inference workers are NOT started here — they remain idle
    until the operator calls POST /camera/connect.
    """
    import hashlib
    import logging

    log = logging.getLogger("circuit_sentinel")
    rt = AppRuntime(settings)
    rt.started_at = datetime.now(timezone.utc).isoformat()

    # --- DB and evidence directory ---
    try:
        from app.database import init_db, recover_interrupted_sessions
        init_db(settings.db_path)
        recovered = recover_interrupted_sessions(settings.db_path)
        if recovered:
            log.warning("Recovered %d interrupted sessions from prior run.", recovered)
        rt.db_ok = True
    except Exception as exc:
        log.error("Database init failed: %s", exc)
        rt.warnings.append(f"DB init failed: {exc}")

    # --- Persistence layer ---
    if settings.persistence_enabled and rt.db_ok:
        rt.writer = BackgroundWriter(
            db_path=settings.db_path,
            evidence_dir=settings.evidence_dir,
            queue_size=settings.writer_queue_size,
            jpeg_quality=settings.jpeg_quality,
            storage_limit_mb=settings.evidence_storage_limit_mb,
        )
        rt.writer.start()

        rt.evidence_mgr = EvidenceManager(
            writer=rt.writer,
            cooldown_seconds=settings.evidence_cooldown_seconds,
            auto_save=settings.auto_save_evidence,
            telemetry_enabled=settings.telemetry_persistence_enabled,
        )

    # --- PCB Detector (load once) ---
    try:
        rt.detector = PCBDetector(
            model_path=settings.model_path,
            runtime=settings.model_runtime,
            input_size=settings.model_input_size,
            inference_threads=settings.inference_threads,
        )
        mi = rt.detector.model_info
        if mi:
            rt.model_sha256 = mi.model_hash
            # Quick warm-up (single dummy inference)
            import numpy as np
            dummy = np.zeros((416, 416, 3), dtype=np.uint8)
            rt.detector.predict(dummy)
        rt.model_ok = True
        log.info("Detector ready: %s runtime=%s input=%dpx",
                 settings.model_path.name, settings.model_runtime, settings.model_input_size)
    except Exception as exc:
        log.error("Detector load failed: %s", exc)
        rt.warnings.append(f"Model unavailable: {exc}")

    # --- System monitor ---
    rt.monitor = SystemMonitor(window=settings.cpu_rolling_window)

    # --- InferenceWorker and Scheduler (created but not started) ---
    # These are created so their references are always valid; .start() is called
    # when the operator requests a camera connection.
    if rt.model_ok and rt.detector is not None:
        quality_gate = QualityGate(
            roi_x1=settings.roi_x1,
            roi_y1=settings.roi_y1,
            roi_x2=settings.roi_x2,
            roi_y2=settings.roi_y2,
            thumbnail_size=settings.quality_thumbnail_size,
            brightness_min=settings.brightness_min,
            brightness_max=settings.brightness_max,
            blur_threshold=settings.blur_threshold,
            glare_pixel_threshold=settings.glare_pixel_threshold,
            glare_fraction_max=settings.glare_fraction_max,
        ) if settings.quality_gate_enabled else None

        temporal_tracker = TemporalTracker(
            window=settings.temporal_window,
            confirm_n=settings.temporal_confirmation_count,
            iou_threshold=settings.temporal_iou_threshold,
            max_age_seconds=settings.temporal_max_age_seconds,
            scene_change_threshold=settings.scene_change_threshold,
        )

        rt.inference_worker = InferenceWorker(
            detector=rt.detector,
            frame_mailbox=rt.frame_mailbox,
            result_mailbox=rt.result_mailbox,
            fps=settings.initial_detection_fps,
            stale_frame_seconds=settings.stale_frame_seconds,
            reporting_conf=settings.reporting_conf,
            quality_gate=quality_gate,
            temporal_tracker=temporal_tracker,
            quality_gate_enabled=settings.quality_gate_enabled,
        )

        rt.scheduler = AdaptiveScheduler(
            inference_worker=rt.inference_worker,
            min_fps=settings.min_detection_fps,
            max_fps=settings.max_detection_fps,
            initial_fps=settings.initial_detection_fps,
            pressure_pct=settings.cpu_pressure_pct,
            overload_pct=settings.cpu_target_pct,
            recovery_pct=settings.cpu_recovery_pct,
            cooldown_seconds=settings.scheduler_cooldown_seconds,
            downshift_samples=settings.cpu_downshift_samples,
            overload_samples=settings.cpu_overload_samples,
            recovery_samples=settings.cpu_recovery_samples,
            sample_interval=settings.cpu_sample_interval,
            monitor=rt.monitor,
        )

        rt.session_mgr = InspectionSessionManager(
            writer=rt.writer,
            inference_worker=rt.inference_worker,
            model_sha256=rt.model_sha256,
        )

    return rt
