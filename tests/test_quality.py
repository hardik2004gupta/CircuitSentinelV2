"""Tests for app.quality: QualityGate and remap_detections."""
import numpy as np
import pytest

from app.quality import QualityGate, remap_detections
from app.schemas import Detection


def _bgr(h, w, val=128):
    return np.full((h, w, 3), val, dtype=np.uint8)


def _det(x1, y1, x2, y2, cls=0, conf=0.5):
    return Detection(class_id=cls, class_name="open_circuit",
                     x1=x1, y1=y1, x2=x2, y2=y2, confidence_raw=conf)


# ---- QualityGate.extract_roi ----

class TestExtractROI:
    def test_valid_roi_returns_crop_and_pixels(self):
        gate = QualityGate(roi_x1=0.0, roi_y1=0.0, roi_x2=1.0, roi_y2=1.0)
        img = _bgr(100, 200)
        crop, (x1, y1, x2, y2) = gate.extract_roi(img)
        assert crop.shape == (100, 200, 3)
        assert x1 == 0 and y1 == 0 and x2 == 200 and y2 == 100

    def test_centered_roi(self):
        gate = QualityGate(roi_x1=0.25, roi_y1=0.25, roi_x2=0.75, roi_y2=0.75)
        img = _bgr(100, 100)
        crop, (x1, y1, x2, y2) = gate.extract_roi(img)
        assert x1 == 25 and y1 == 25 and x2 == 75 and y2 == 75
        assert crop.shape == (50, 50, 3)

    def test_degenerate_roi_raises(self):
        gate = QualityGate(roi_x1=0.5, roi_y1=0.5, roi_x2=0.5, roi_y2=0.6)
        with pytest.raises(ValueError):
            gate.extract_roi(_bgr(10, 10))

    def test_tiny_image_clips_correctly(self):
        gate = QualityGate(roi_x1=0.1, roi_y1=0.1, roi_x2=0.9, roi_y2=0.9)
        img = _bgr(5, 5)
        crop, (x1, y1, x2, y2) = gate.extract_roi(img)
        assert x2 > x1 and y2 > y1
        assert crop.size > 0


# ---- QualityGate.assess ----

class TestAssessQuality:
    def _gate(self):
        return QualityGate(
            brightness_min=40.0, brightness_max=215.0,
            blur_threshold=40.0, glare_pixel_threshold=250, glare_fraction_max=0.08,
        )

    def test_well_lit_sharp_image_is_acceptable(self):
        gate = self._gate()
        img = np.random.randint(80, 180, (100, 100, 3), dtype=np.uint8)
        qr = gate.assess(img, framing_confirmed=True)
        assert qr.is_acceptable

    def test_dark_image_flagged(self):
        gate = self._gate()
        img = _bgr(100, 100, val=10)
        qr = gate.assess(img, framing_confirmed=True)
        assert "TOO_DARK" in qr.flags
        assert not qr.is_acceptable

    def test_bright_image_flagged(self):
        gate = self._gate()
        img = _bgr(100, 100, val=240)
        qr = gate.assess(img, framing_confirmed=True)
        assert "TOO_BRIGHT" in qr.flags
        assert not qr.is_acceptable

    def test_blurry_flat_image_flagged(self):
        gate = self._gate()
        img = _bgr(100, 100, val=128)  # uniform → 0 Laplacian variance
        qr = gate.assess(img, framing_confirmed=True)
        assert "BLURRY" in qr.flags
        assert not qr.is_acceptable

    def test_glare_flagged(self):
        gate = self._gate()
        img = _bgr(100, 100, val=128)
        img[:, :50, :] = 255  # 50% saturated pixels
        qr = gate.assess(img, framing_confirmed=True)
        assert "EXCESSIVE_GLARE" in qr.flags

    def test_framing_unconfirmed_flag(self):
        gate = self._gate()
        img = np.random.randint(80, 180, (100, 100, 3), dtype=np.uint8)
        qr = gate.assess(img, framing_confirmed=False)
        assert "FRAMING_UNCONFIRMED" in qr.flags
        assert not qr.is_acceptable

    def test_framing_confirmed_no_framing_flag(self):
        gate = self._gate()
        img = np.random.randint(80, 180, (100, 100, 3), dtype=np.uint8)
        qr = gate.assess(img, framing_confirmed=True)
        assert "FRAMING_UNCONFIRMED" not in qr.flags

    def test_quality_ms_non_negative(self):
        gate = self._gate()
        qr = gate.assess(_bgr(50, 50))
        assert qr.quality_ms >= 0.0

    def test_metrics_ranges(self):
        gate = self._gate()
        img = np.random.randint(50, 200, (100, 100, 3), dtype=np.uint8)
        qr = gate.assess(img, framing_confirmed=True)
        assert 0 <= qr.brightness <= 255
        assert qr.blur_score >= 0
        assert 0.0 <= qr.glare_fraction <= 1.0


# ---- remap_detections ----

class TestRemapDetections:
    def test_simple_offset(self):
        roi_px = (100, 50, 400, 300)
        d = _det(10, 20, 50, 60)
        result = remap_detections([d], roi_px, 640, 480)
        assert len(result) == 1
        assert result[0].x1 == pytest.approx(110.0)
        assert result[0].y1 == pytest.approx(70.0)
        assert result[0].x2 == pytest.approx(150.0)
        assert result[0].y2 == pytest.approx(110.0)

    def test_clips_to_full_frame_bounds(self):
        roi_px = (600, 460, 640, 480)
        d = _det(0, 0, 100, 100)
        result = remap_detections([d], roi_px, 640, 480)
        # x2 = 600+100 = 700 → clipped to 640; y2 = 460+100 = 560 → clipped to 480
        assert len(result) == 1
        assert result[0].x2 == pytest.approx(640.0)
        assert result[0].y2 == pytest.approx(480.0)

    def test_degenerate_after_clip_skipped(self):
        roi_px = (630, 470, 640, 480)
        d = _det(15, 15, 25, 25)  # entirely outside full frame after offset
        result = remap_detections([d], roi_px, 640, 480)
        assert len(result) == 0

    def test_empty_input(self):
        assert remap_detections([], (0, 0, 100, 100), 640, 480) == []

    def test_preserves_class_and_confidence(self):
        roi_px = (0, 0, 320, 240)
        d = Detection(class_id=3, class_name="spur",
                      x1=5, y1=5, x2=10, y2=10, confidence_raw=0.77)
        result = remap_detections([d], roi_px, 640, 480)
        assert result[0].class_id == 3
        assert result[0].class_name == "spur"
        assert result[0].confidence_raw == pytest.approx(0.77)

    def test_zero_roi_offset(self):
        roi_px = (0, 0, 640, 480)
        d = _det(10, 20, 50, 60)
        result = remap_detections([d], roi_px, 640, 480)
        assert result[0].x1 == pytest.approx(10.0)
        assert result[0].y1 == pytest.approx(20.0)
