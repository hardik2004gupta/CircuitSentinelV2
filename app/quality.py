"""ROI extraction and optical quality assessment for PCB inspection."""
from __future__ import annotations

import time
from typing import Optional

import cv2
import numpy as np

from app.schemas import Detection, QualityResult


class QualityGate:
    """Extracts a fixed rectangular ROI and assesses optical quality metrics."""

    def __init__(
        self,
        roi_x1: float = 0.15,
        roi_y1: float = 0.15,
        roi_x2: float = 0.85,
        roi_y2: float = 0.85,
        thumbnail_size: int = 320,
        brightness_min: float = 40.0,
        brightness_max: float = 215.0,
        blur_threshold: float = 40.0,
        glare_pixel_threshold: int = 250,
        glare_fraction_max: float = 0.08,
    ) -> None:
        self._roi = (roi_x1, roi_y1, roi_x2, roi_y2)
        self._thumb_size = thumbnail_size
        self._brightness_min = brightness_min
        self._brightness_max = brightness_max
        self._blur_threshold = blur_threshold
        self._glare_pixel_threshold = glare_pixel_threshold
        self._glare_fraction_max = glare_fraction_max

    @property
    def roi_norm(self) -> tuple[float, float, float, float]:
        return self._roi

    def extract_roi(
        self, image_bgr: np.ndarray
    ) -> tuple[np.ndarray, tuple[int, int, int, int]]:
        """Return (roi_crop, (x1, y1, x2, y2)) in pixel coordinates.

        Raises ValueError for degenerate or empty ROI.
        Never mutates image_bgr.
        """
        h, w = image_bgr.shape[:2]
        x1 = int(self._roi[0] * w)
        y1 = int(self._roi[1] * h)
        x2 = int(self._roi[2] * w)
        y2 = int(self._roi[3] * h)
        x1, x2 = max(0, min(x1, w)), max(0, min(x2, w))
        y1, y2 = max(0, min(y1, h)), max(0, min(y2, h))
        if x2 <= x1 or y2 <= y1:
            raise ValueError(
                f"Degenerate ROI pixel coords: ({x1},{y1})-({x2},{y2}) "
                f"for image {w}x{h}"
            )
        crop = image_bgr[y1:y2, x1:x2]
        if crop.size == 0:
            raise ValueError("ROI crop is empty after clipping")
        return crop, (x1, y1, x2, y2)

    def assess(
        self,
        roi_crop: np.ndarray,
        framing_confirmed: bool = False,
    ) -> QualityResult:
        """Compute brightness, blur, and glare on a small grayscale thumbnail."""
        t0 = time.perf_counter()

        h, w = roi_crop.shape[:2]
        max_dim = max(1, self._thumb_size)
        scale = min(max_dim / max(w, h, 1), 1.0)
        tw = max(1, int(w * scale))
        th = max(1, int(h * scale))

        gray = cv2.cvtColor(roi_crop, cv2.COLOR_BGR2GRAY) if roi_crop.ndim == 3 else roi_crop
        thumb = cv2.resize(gray, (tw, th), interpolation=cv2.INTER_AREA)

        brightness = float(thumb.mean())
        blur_score = float(cv2.Laplacian(thumb, cv2.CV_64F).var())
        glare_fraction = float(np.mean(thumb > self._glare_pixel_threshold))

        flags: list[str] = []
        guidance: list[str] = []

        if brightness < self._brightness_min:
            flags.append("TOO_DARK")
            guidance.append("Increase illumination")
        elif brightness > self._brightness_max:
            flags.append("TOO_BRIGHT")
            guidance.append("Reduce direct illumination")

        if blur_score < self._blur_threshold:
            flags.append("BLURRY")
            guidance.append("Stabilize camera; refocus if needed")

        if glare_fraction > self._glare_fraction_max:
            flags.append("EXCESSIVE_GLARE")
            guidance.append("Change light angle; reduce direct illumination")

        if not framing_confirmed:
            flags.append("FRAMING_UNCONFIRMED")
            guidance.append("Press F to confirm PCB framing (or --confirm-framing)")

        quality_ms = (time.perf_counter() - t0) * 1000

        return QualityResult(
            brightness=round(brightness, 1),
            blur_score=round(blur_score, 1),
            glare_fraction=round(glare_fraction, 4),
            framing_confirmed=framing_confirmed,
            is_acceptable=len(flags) == 0,
            flags=flags,
            guidance=guidance,
            quality_ms=round(quality_ms, 3),
        )


def remap_detections(
    detections: list[Detection],
    roi_px: tuple[int, int, int, int],
    full_w: int,
    full_h: int,
) -> list[Detection]:
    """Offset bounding boxes from ROI-relative to full-frame coordinates.

    Skips any detection that becomes degenerate after clipping.
    """
    rx1, ry1, _rx2, _ry2 = roi_px
    remapped: list[Detection] = []
    for d in detections:
        nx1 = max(0.0, min(rx1 + d.x1, float(full_w)))
        ny1 = max(0.0, min(ry1 + d.y1, float(full_h)))
        nx2 = max(0.0, min(rx1 + d.x2, float(full_w)))
        ny2 = max(0.0, min(ry1 + d.y2, float(full_h)))
        if nx2 <= nx1 or ny2 <= ny1:
            continue
        remapped.append(Detection(
            class_id=d.class_id,
            class_name=d.class_name,
            x1=nx1, y1=ny1, x2=nx2, y2=ny2,
            confidence_raw=d.confidence_raw,
            confidence_calibrated=d.confidence_calibrated,
            confirmed=d.confirmed,
            temporal_support=d.temporal_support,
        ))
    return remapped
