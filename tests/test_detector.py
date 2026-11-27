"""Tests for app/detector.py — unit tests that do not require a real model."""

import numpy as np
import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch


# ---------------------------------------------------------------------------
# Tests that do NOT need a real model
# ---------------------------------------------------------------------------

def test_clip_box_within_bounds():
    from app.detector import _clip_box
    assert _clip_box(10, 20, 100, 200, 640, 480) == (10, 20, 100, 200)


def test_clip_box_negative_coordinates():
    from app.detector import _clip_box
    x1, y1, x2, y2 = _clip_box(-10, -5, 50, 60, 640, 480)
    assert x1 == 0.0
    assert y1 == 0.0
    assert x2 == 50
    assert y2 == 60


def test_clip_box_exceeds_image():
    from app.detector import _clip_box
    x1, y1, x2, y2 = _clip_box(600, 400, 700, 500, 640, 480)
    assert x2 == 640
    assert y2 == 480


def test_clip_box_full_exceedance():
    from app.detector import _clip_box
    result = _clip_box(-100, -100, 1000, 1000, 100, 100)
    assert result == (0, 0, 100, 100)


def test_missing_model_raises():
    from app.detector import PCBDetector
    with pytest.raises(FileNotFoundError):
        PCBDetector("nonexistent/path/model.pt", runtime="pytorch")


def test_missing_openvino_dir_raises():
    from app.detector import PCBDetector
    with pytest.raises(FileNotFoundError):
        PCBDetector("nonexistent_openvino_dir", runtime="openvino")


def test_invalid_runtime_raises():
    from app.detector import PCBDetector
    with pytest.raises(ValueError, match="Unsupported runtime"):
        PCBDetector("models/best.pt", runtime="tensorrt")


def test_predict_rejects_none_image():
    """predict() must raise ValueError for None, not silently fail."""
    from app.detector import PCBDetector

    mock_model = MagicMock()
    mock_info = MagicMock()

    det = object.__new__(PCBDetector)
    det._model = mock_model
    det._model_info = mock_info
    det._runtime = "pytorch"
    det._input_size = 416
    det._candidate_conf = 0.05
    det._inference_threads = 2
    det._model_path = Path("models/best.pt")

    with pytest.raises(ValueError, match="empty"):
        det.predict(None)


def test_predict_rejects_wrong_shape():
    from app.detector import PCBDetector

    det = object.__new__(PCBDetector)
    det._model = MagicMock()
    det._model_info = MagicMock()
    det._runtime = "pytorch"
    det._input_size = 416
    det._candidate_conf = 0.05
    det._inference_threads = 2
    det._model_path = Path("models/best.pt")

    with pytest.raises(ValueError, match="BGR"):
        det.predict(np.zeros((100, 100), dtype=np.uint8))  # 2D, not 3-channel


def test_annotate_does_not_mutate_original():
    """annotate() must draw on a copy, never modifying the input."""
    from app.detector import PCBDetector
    from app.schemas import Detection, ModelInfo, PredictionResult

    det = object.__new__(PCBDetector)

    image = np.zeros((480, 640, 3), dtype=np.uint8)
    original_copy = image.copy()

    result = PredictionResult(
        image_width=640,
        image_height=480,
        detections=[
            Detection(
                class_id=0, class_name="open_circuit",
                x1=10.0, y1=20.0, x2=100.0, y2=80.0,
                confidence_raw=0.9,
            )
        ],
    )

    annotated = det.annotate(image, result)

    assert np.array_equal(image, original_copy), "annotate() mutated the original image"
    assert not np.array_equal(annotated, original_copy), "annotated image should differ"


def test_annotate_empty_detections():
    from app.detector import PCBDetector
    from app.schemas import PredictionResult

    det = object.__new__(PCBDetector)
    image = np.zeros((480, 640, 3), dtype=np.uint8)
    result = PredictionResult(image_width=640, image_height=480, detections=[])
    annotated = det.annotate(image, result)
    assert annotated.shape == image.shape
    assert np.array_equal(annotated, image)


def test_detection_schema():
    from app.schemas import Detection
    d = Detection(
        class_id=0, class_name="open_circuit",
        x1=10.0, y1=20.0, x2=100.0, y2=80.0,
        confidence_raw=0.91,
    )
    assert d.xyxy == (10.0, 20.0, 100.0, 80.0)
    assert d.width == pytest.approx(90.0)
    assert d.height == pytest.approx(60.0)
    assert d.confidence_calibrated is None


def test_prediction_result_schema():
    from app.schemas import Detection, PredictionResult
    result = PredictionResult(image_width=640, image_height=480)
    assert result.detections == []
    assert result.model_info is None


# ---------------------------------------------------------------------------
# Integration smoke test — skipped when model files are absent
# ---------------------------------------------------------------------------

PYTORCH_PATH = Path("models/best.pt")
OPENVINO_PATH = Path("models/best_openvino_model")

has_pytorch = pytest.mark.skipif(
    not PYTORCH_PATH.exists(),
    reason="models/best.pt not present — checkpoint dependency unresolved"
)

has_openvino = pytest.mark.skipif(
    not OPENVINO_PATH.exists() or not any(OPENVINO_PATH.glob("*.xml")),
    reason="models/best_openvino_model/*.xml not present — export not completed"
)


@has_pytorch
def test_pytorch_inference_smoke():
    """Real model: basic forward pass returns valid geometry and confidences."""
    from app.detector import PCBDetector

    det = PCBDetector(PYTORCH_PATH, runtime="pytorch", input_size=416, candidate_conf=0.05)
    assert det.is_ready

    dummy = np.zeros((416, 416, 3), dtype=np.uint8)
    result = det.predict(dummy)

    assert result.image_width == 416
    assert result.image_height == 416
    for d in result.detections:
        assert 0.0 <= d.confidence_raw <= 1.0
        assert 0.0 <= d.x1 < d.x2 <= 416
        assert 0.0 <= d.y1 < d.y2 <= 416


@has_openvino
def test_openvino_inference_smoke():
    from app.detector import PCBDetector

    det = PCBDetector(OPENVINO_PATH, runtime="openvino", input_size=416, candidate_conf=0.05)
    assert det.is_ready

    dummy = np.zeros((416, 416, 3), dtype=np.uint8)
    result = det.predict(dummy)

    for d in result.detections:
        assert 0.0 <= d.confidence_raw <= 1.0
        assert 0.0 <= d.x1 < d.x2 <= 416
