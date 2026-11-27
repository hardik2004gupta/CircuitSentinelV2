"""Core data structures for inference results and the live pipeline.

The bottom section adds Pydantic models used exclusively by the FastAPI layer.
Internal pipeline code uses only the dataclass types above.
"""

from __future__ import annotations
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

import numpy as np


# Canonical PCB defect class names used throughout the project.
# Actual numeric class IDs are determined from the loaded checkpoint metadata.
PCB_DEFECT_CLASSES = [
    "open_circuit",
    "short_circuit",
    "mouse_bite",
    "spur",
    "spurious_copper",
    "missing_hole",
]


class InspectionVerdict(Enum):
    """Mutually exclusive inspection outcome for the current observation."""
    UNAVAILABLE = "UNAVAILABLE"
    RECAPTURE_REQUIRED = "RECAPTURE_REQUIRED"
    DEFECT_FOUND = "DEFECT_FOUND"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    NO_DEFECT_OBSERVED = "NO_DEFECT_OBSERVED"


class SessionState(Enum):
    """Inspection session lifecycle states."""
    IDLE = "IDLE"
    INSPECTING = "INSPECTING"
    PAUSED = "PAUSED"
    FINALIZED = "FINALIZED"


VALID_DISPOSITIONS = frozenset(
    {"pending", "confirmed_defect", "operator_cleared", "inconclusive"}
)


@dataclass
class QualityResult:
    """Optical quality assessment output for one ROI crop."""
    brightness: float
    blur_score: float
    glare_fraction: float
    framing_confirmed: bool
    is_acceptable: bool
    flags: list[str]
    guidance: list[str]
    quality_ms: float = 0.0


@dataclass
class Detection:
    class_id: int
    class_name: str
    # Bounding box in original full-image pixel coordinates [x1, y1, x2, y2].
    x1: float
    y1: float
    x2: float
    y2: float
    confidence_raw: float
    confidence_calibrated: Optional[float] = None
    # Phase 4: temporal consistency fields
    confirmed: bool = False
    temporal_support: int = 0

    @property
    def xyxy(self) -> tuple[float, float, float, float]:
        return (self.x1, self.y1, self.x2, self.y2)

    @property
    def width(self) -> float:
        return self.x2 - self.x1

    @property
    def height(self) -> float:
        return self.y2 - self.y1


@dataclass
class ModelInfo:
    name: str
    runtime: str
    input_size: int
    model_hash: str
    # Maps numeric class ID (int) to canonical class name string.
    class_map: dict[int, str]


@dataclass
class InferenceTiming:
    preprocess_ms: float = 0.0
    model_ms: float = 0.0
    postprocess_ms: float = 0.0

    @property
    def total_ms(self) -> float:
        return self.preprocess_ms + self.model_ms + self.postprocess_ms


@dataclass
class PredictionResult:
    image_width: int
    image_height: int
    detections: list[Detection] = field(default_factory=list)
    model_info: Optional[ModelInfo] = None
    timing: Optional[InferenceTiming] = None


# ---------------------------------------------------------------------------
# Phase 2 — live pipeline
# ---------------------------------------------------------------------------

@dataclass
class FramePacket:
    """An acquired camera frame with metadata.
    Immutable by convention — never modify image_bgr after publishing to mailbox.
    """
    source_generation: str
    frame_id: int
    received_monotonic_ns: int
    received_utc: str
    width: int
    height: int
    image_bgr: np.ndarray = field(repr=False, compare=False)


@dataclass
class SessionRecord:
    """An active or finalized inspection session."""
    session_id: str
    board_label: str
    zone_id: str
    started_at: str
    state: SessionState
    model_sha256: Optional[str] = None
    profile_json: Optional[str] = None
    finished_at: Optional[str] = None
    operator_disposition: str = "pending"
    notes: Optional[str] = None


@dataclass
class EvidenceSaveRequest:
    """Snapshot of evidence to be persisted by the background writer.
    Immutable after creation — the writer never touches live pipeline state.
    """
    evidence_id: str
    session_id: str
    source_generation: str
    frame_id: int
    zone_id: str
    captured_at: str
    verdict: str
    quality_json: Optional[str]
    timing_json: Optional[str]
    reason_codes_json: Optional[str]
    annotated_bgr: "np.ndarray"      # captured at request time
    detections: "list[Detection]"


@dataclass
class LiveResult:
    """Latest inference result from the continuous inspection pipeline."""
    source_generation: str
    frame_id: int
    frame_received_monotonic_ns: int
    frame_received_utc: str
    image_width: int
    image_height: int
    detections: list[Detection]
    model_runtime: str
    model_input_size: int
    inference_timing: InferenceTiming
    receipt_to_result_ms: float
    annotated_bgr: np.ndarray = field(repr=False, compare=False)
    published_monotonic_ns: int = field(default_factory=time.monotonic_ns)
    # Phase 4 fields (optional for backward compatibility)
    roi_px: Optional[tuple[int, int, int, int]] = None
    quality_result: Optional[QualityResult] = None
    verdict: Optional[InspectionVerdict] = None
    verdict_reason: str = ""
    inference_executed: bool = True
    quality_ms: float = 0.0
    temporal_ms: float = 0.0


# ---------------------------------------------------------------------------
# Phase 6 — Pydantic models for FastAPI request/response bodies
# ---------------------------------------------------------------------------
try:
    from pydantic import BaseModel, Field as PField
    _PYDANTIC_OK = True
except ImportError:
    _PYDANTIC_OK = False

if _PYDANTIC_OK:
    class DetectionOut(BaseModel):
        class_id: int
        class_name: str
        x1: float
        y1: float
        x2: float
        y2: float
        confidence_raw: float
        confidence_calibrated: Optional[float] = None
        confirmed: bool = False
        temporal_support: int = 0

    class QualityOut(BaseModel):
        brightness: float
        blur_score: float
        glare_fraction: float
        framing_confirmed: bool
        is_acceptable: bool
        flags: list[str]
        guidance: list[str]
        quality_ms: float

    class TimingOut(BaseModel):
        preprocess_ms: float
        model_ms: float
        postprocess_ms: float
        total_ms: float
        receipt_to_result_ms: float

    class LiveStateOut(BaseModel):
        """Snapshot published over WebSocket and GET /api/v1/status/live."""
        verdict: str
        verdict_reason: str
        session_state: str
        detections: list[DetectionOut]
        inference_fps: float
        last_latency_ms: float
        frame_id: int
        frame_received_utc: str
        inference_executed: bool
        quality: Optional[QualityOut] = None
        timing: Optional[TimingOut] = None
        camera_state: str
        session_id: Optional[str] = None
        source_generation: str = ""

    class SystemHealthOut(BaseModel):
        status: str
        model_ok: bool
        db_ok: bool
        camera_state: str
        session_state: str
        warnings: list[str]
        started_at: str
        model_sha256: str
        app_version: str = "2.0.0"

    class TelemetryOut(BaseModel):
        sys_cpu_pct: float
        rss_mb: float
        inference_fps: float
        last_latency_ms: float
        scheduler_state: str
        target_fps: float
        camera_state: str
        session_state: str
        session_id: Optional[str] = None
        sampled_at: str

    class CameraConnectRequest(BaseModel):
        url: str = PField(..., description="MJPEG stream URL or device index string")
        width: int = 1280
        height: int = 720
        fps: int = 15

    class SessionStartRequest(BaseModel):
        board_label: str = PField(default="PCB-001", max_length=64)
        zone_id: str = PField(default="ZONE-A", max_length=32)

    class DispositionUpdateRequest(BaseModel):
        disposition: str
        notes: Optional[str] = None

    class SessionOut(BaseModel):
        session_id: str
        board_label: str
        zone_id: str
        started_at: str
        state: str
        model_sha256: Optional[str] = None
        finished_at: Optional[str] = None
        operator_disposition: str
        notes: Optional[str] = None

    class EvidenceOut(BaseModel):
        evidence_id: str
        session_id: str
        frame_id: int
        zone_id: str
        captured_at: str
        verdict: str
        image_path: Optional[str] = None
        quality: Optional[Any] = None
        timing: Optional[Any] = None
        reason_codes: Optional[Any] = None

    class ManualSaveRequest(BaseModel):
        zone_id: str = "ZONE-A"

    class ReviewRequest(BaseModel):
        disposition: str
        notes: Optional[str] = None

    class ReviewOut(BaseModel):
        evidence_id: str
        reviewed_at: str
        disposition: str
        notes: Optional[str] = None

    class ErrorOut(BaseModel):
        detail: str
