"""Temporal consistency tracking and inspection verdict computation."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np

from app.schemas import Detection, InspectionVerdict, QualityResult


def _iou(a: Detection, b: Detection) -> float:
    """Intersection-over-union for two detections."""
    ix1 = max(a.x1, b.x1); iy1 = max(a.y1, b.y1)
    ix2 = min(a.x2, b.x2); iy2 = min(a.y2, b.y2)
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    area_a = max(0.0, a.x2 - a.x1) * max(0.0, a.y2 - a.y1)
    area_b = max(0.0, b.x2 - b.x1) * max(0.0, b.y2 - b.y1)
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


@dataclass
class _HistoryEntry:
    detections: list[Detection]
    timestamp: float
    source_generation: str


class TemporalTracker:
    """Lightweight bounded history with class-and-IoU matching.

    Marks each current-frame detection as confirmed (appeared in >= confirm_n
    of the last window observations) or provisional. Never stores full images.
    """

    def __init__(
        self,
        window: int = 3,
        confirm_n: int = 2,
        iou_threshold: float = 0.30,
        max_age_seconds: float = 1.5,
        scene_change_threshold: float = 20.0,
    ) -> None:
        self._window = window
        self._confirm_n = confirm_n
        self._iou_threshold = iou_threshold
        self._max_age = max_age_seconds
        self._scene_threshold = scene_change_threshold
        self._history: list[_HistoryEntry] = []
        self._prev_thumb: Optional[np.ndarray] = None
        self._valid_obs: int = 0

    @property
    def valid_obs_count(self) -> int:
        return self._valid_obs

    def reset(self, reason: str = "") -> None:
        self._history.clear()
        self._prev_thumb = None
        self._valid_obs = 0

    def _make_thumb(self, image: np.ndarray) -> np.ndarray:
        if image is None or image.size == 0:
            return np.zeros((64, 64), dtype=np.uint8)
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
        return cv2.resize(gray, (64, 64), interpolation=cv2.INTER_AREA)

    def _scene_changed(self, thumb: np.ndarray) -> bool:
        if self._prev_thumb is None:
            return False
        diff = float(np.mean(
            np.abs(thumb.astype(np.float32) - self._prev_thumb.astype(np.float32))
        ))
        return diff > self._scene_threshold

    def update(
        self,
        detections: list[Detection],
        roi_image: np.ndarray,
        source_generation: str,
        timestamp: Optional[float] = None,
    ) -> list[Detection]:
        """Update history, mark confirmed/provisional, return annotated detections."""
        if timestamp is None:
            timestamp = time.monotonic()

        # Expire old or wrong-generation entries
        self._history = [
            e for e in self._history
            if (timestamp - e.timestamp <= self._max_age
                and e.source_generation == source_generation)
        ]

        # Scene change → wipe history
        thumb = self._make_thumb(roi_image)
        if self._scene_changed(thumb):
            self._history.clear()
            self._valid_obs = 0
        self._prev_thumb = thumb

        # Need at least (confirm_n - 1) history entries for any confirmation
        min_history = self._confirm_n - 1
        annotated: list[Detection] = []
        for det in detections:
            support = 0
            for entry in self._history:
                # One match per history entry (no double-counting)
                for prev in entry.detections:
                    if (prev.class_id == det.class_id
                            and _iou(prev, det) >= self._iou_threshold):
                        support += 1
                        break
            confirmed = (
                support >= min_history
                and len(self._history) >= min_history
            )
            annotated.append(Detection(
                class_id=det.class_id,
                class_name=det.class_name,
                x1=det.x1, y1=det.y1, x2=det.x2, y2=det.y2,
                confidence_raw=det.confidence_raw,
                confidence_calibrated=det.confidence_calibrated,
                confirmed=confirmed,
                temporal_support=support,
            ))

        # Push current observation (bounded by window size)
        self._history.append(_HistoryEntry(
            detections=annotated,
            timestamp=timestamp,
            source_generation=source_generation,
        ))
        while len(self._history) > self._window:
            self._history.pop(0)

        self._valid_obs += 1
        return annotated


def compute_verdict(
    camera_available: bool,
    scheduler_paused: bool,
    quality_result: Optional[QualityResult],
    detections: list[Detection],
    quality_gate_enabled: bool,
    quality_gate_overridden: bool,
    framing_confirmed: bool,
    valid_obs_count: int,
    reporting_conf: float,
) -> tuple[InspectionVerdict, str]:
    """Compute inspection verdict. Precedence: UNAVAILABLE > RECAPTURE > DEFECT > REVIEW > NO_DEFECT."""

    if not camera_available or scheduler_paused:
        return InspectionVerdict.UNAVAILABLE, "inference paused or camera unavailable"

    if quality_result is None:
        return InspectionVerdict.UNAVAILABLE, "no quality assessment available"

    # RECAPTURE_REQUIRED (gate active, not overridden, quality failed)
    if quality_gate_enabled and not quality_gate_overridden and not quality_result.is_acceptable:
        flags_str = "; ".join(quality_result.flags) if quality_result.flags else "unknown"
        return InspectionVerdict.RECAPTURE_REQUIRED, flags_str

    # DEFECT_FOUND: confirmed + above reporting threshold + quality actually OK
    if quality_result.is_acceptable:
        confirmed_above = [
            d for d in detections
            if d.confirmed and d.confidence_raw >= reporting_conf
        ]
        if confirmed_above:
            return (
                InspectionVerdict.DEFECT_FOUND,
                f"{len(confirmed_above)} confirmed defect(s)",
            )

    # REVIEW_REQUIRED: gate overridden with bad quality
    if quality_gate_overridden and not quality_result.is_acceptable:
        return (
            InspectionVerdict.REVIEW_REQUIRED,
            "quality gate overridden: " + "; ".join(quality_result.flags),
        )

    # REVIEW_REQUIRED: unconfirmed candidates above reporting threshold
    any_above = [d for d in detections if d.confidence_raw >= reporting_conf]
    if any_above:
        confirmed_count = sum(1 for d in any_above if d.confirmed)
        return (
            InspectionVerdict.REVIEW_REQUIRED,
            f"{len(any_above)} candidate(s): {confirmed_count} confirmed",
        )

    # NO_DEFECT_OBSERVED: quality OK, framing confirmed, enough observations, no candidates
    if quality_result.is_acceptable and framing_confirmed and valid_obs_count >= 2:
        return (
            InspectionVerdict.NO_DEFECT_OBSERVED,
            "quality OK; no candidates under reporting policy",
        )

    # Still accumulating observations or framing not confirmed
    return (
        InspectionVerdict.REVIEW_REQUIRED,
        "accumulating observations or framing unconfirmed",
    )
