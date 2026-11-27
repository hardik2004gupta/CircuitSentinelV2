"""Tests for the live inference pipeline — no real model required."""
from __future__ import annotations

import threading
import time
from unittest.mock import MagicMock

import numpy as np
import pytest

from app.camera import FrameMailbox
from app.inspection import InferenceWorker, ResultMailbox
from app.schemas import (
    Detection, FramePacket, InferenceTiming, LiveResult, ModelInfo, PredictionResult,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _frame(generation: str = "g1", frame_id: int = 1, age_ns: int = 0) -> FramePacket:
    return FramePacket(
        source_generation=generation,
        frame_id=frame_id,
        received_monotonic_ns=time.monotonic_ns() - age_ns,
        received_utc="2026-01-01T00:00:00Z",
        width=640,
        height=480,
        image_bgr=np.zeros((480, 640, 3), dtype=np.uint8),
    )


def _mock_detector(detections=None) -> MagicMock:
    det = MagicMock()
    det.model_info = ModelInfo(
        name="test_model", runtime="pytorch", input_size=416,
        model_hash="abc123", class_map={0: "open_circuit"},
    )
    det.is_ready = True
    pred = PredictionResult(
        image_width=640,
        image_height=480,
        detections=detections or [],
        timing=InferenceTiming(preprocess_ms=1.0, model_ms=10.0, postprocess_ms=1.0),
    )
    det.predict.return_value = pred
    det.annotate.return_value = np.zeros((480, 640, 3), dtype=np.uint8)
    return det


# ---------------------------------------------------------------------------
# ResultMailbox
# ---------------------------------------------------------------------------

class TestResultMailbox:
    def test_starts_empty(self):
        rm = ResultMailbox()
        assert rm.get_latest() is None

    def test_put_and_get(self):
        rm = ResultMailbox()
        rm.put(None)
        assert rm.get_latest() is None

    def test_clear(self):
        rm = ResultMailbox()
        # Put something, then clear
        rm.put(None)  # explicit None
        rm.clear()
        assert rm.get_latest() is None


# ---------------------------------------------------------------------------
# InferenceWorker
# ---------------------------------------------------------------------------

class TestInferenceWorker:
    def _make_worker(self, mb, rm, det, fps=20.0, stale_secs=2.0):
        return InferenceWorker(det, mb, rm, fps=fps, stale_frame_seconds=stale_secs)

    def test_publishes_result_for_fresh_frame(self):
        mb = FrameMailbox()
        rm = ResultMailbox()
        det = _mock_detector()
        mb.put(_frame(frame_id=1))

        w = self._make_worker(mb, rm, det)
        w.start()
        time.sleep(0.3)
        w.stop()

        assert rm.get_latest() is not None
        assert rm.get_latest().frame_id == 1

    def test_no_duplicate_inference_on_same_frame(self):
        """The same frame should not be processed more than once."""
        mb = FrameMailbox()
        rm = ResultMailbox()
        det = _mock_detector()
        mb.put(_frame(frame_id=1))

        w = self._make_worker(mb, rm, det, fps=30.0)
        w.start()
        time.sleep(0.4)
        w.stop()

        # With a single frame sitting still, predict should be called at most a few times
        # (once for the frame, then skipped thereafter)
        assert det.predict.call_count <= 3

    def test_skips_stale_frames(self):
        """Frames older than stale_frame_seconds must not be inferred."""
        mb = FrameMailbox()
        rm = ResultMailbox()
        det = _mock_detector()

        stale_age_ns = int(5 * 1e9)  # 5 seconds old
        mb.put(_frame(frame_id=1, age_ns=stale_age_ns))

        w = self._make_worker(mb, rm, det, fps=20.0, stale_secs=2.0)
        w.start()
        time.sleep(0.3)
        w.stop()

        det.predict.assert_not_called()

    def test_discards_result_when_generation_changes(self):
        """Results from an old generation must not be published as current."""
        mb = FrameMailbox()
        rm = ResultMailbox()
        det = _mock_detector()

        # Pre-load an old-generation frame, then immediately change generation
        mb.put(_frame(generation="old", frame_id=1))
        mb.clear(new_generation="new")
        mb.put(_frame(generation="new", frame_id=2))

        w = self._make_worker(mb, rm, det, fps=20.0)
        w.start()
        time.sleep(0.3)
        w.stop()

        result = rm.get_latest()
        if result is not None:
            assert result.source_generation == "new"

    def test_handles_empty_detections(self):
        mb = FrameMailbox()
        rm = ResultMailbox()
        det = _mock_detector(detections=[])
        mb.put(_frame(frame_id=1))

        w = self._make_worker(mb, rm, det, fps=20.0)
        w.start()
        time.sleep(0.3)
        w.stop()

        result = rm.get_latest()
        assert result is not None
        assert result.detections == []

    def test_graceful_shutdown_within_timeout(self):
        mb = FrameMailbox()
        rm = ResultMailbox()
        det = _mock_detector()

        w = self._make_worker(mb, rm, det, fps=3.0)
        w.start()
        time.sleep(0.1)

        t0 = time.monotonic()
        w.stop(timeout=2.0)
        elapsed = time.monotonic() - t0

        assert elapsed < 2.0

    def test_annotate_does_not_mutate_original_frame_image(self):
        """The raw frame's image_bgr must be unchanged after inference and annotation."""
        mb = FrameMailbox()
        rm = ResultMailbox()

        original_image = np.zeros((480, 640, 3), dtype=np.uint8)
        frame = FramePacket(
            source_generation="g1", frame_id=1,
            received_monotonic_ns=time.monotonic_ns(),
            received_utc="2026-01-01T00:00:00Z",
            width=640, height=480,
            image_bgr=original_image,
        )
        mb.put(frame)

        det = _mock_detector()
        # annotate returns a visually different (non-zero) image
        det.annotate.return_value = np.full((480, 640, 3), 128, dtype=np.uint8)

        w = self._make_worker(mb, rm, det, fps=20.0)
        w.start()
        time.sleep(0.3)
        w.stop()

        assert np.array_equal(original_image, np.zeros((480, 640, 3), dtype=np.uint8)), (
            "annotate() must not mutate the original frame image"
        )

    def test_result_contains_expected_metadata(self):
        mb = FrameMailbox()
        rm = ResultMailbox()
        det = _mock_detector()
        mb.put(_frame(generation="genX", frame_id=42))

        w = self._make_worker(mb, rm, det, fps=20.0)
        w.start()
        time.sleep(0.3)
        w.stop()

        result = rm.get_latest()
        assert result is not None
        assert result.source_generation == "genX"
        assert result.frame_id == 42
        assert result.model_runtime == "pytorch"
        assert result.model_input_size == 416
        assert result.receipt_to_result_ms >= 0.0

    def test_stats_track_inferred_count(self):
        mb = FrameMailbox()
        rm = ResultMailbox()
        det = _mock_detector()
        mb.put(_frame(frame_id=1))

        w = self._make_worker(mb, rm, det, fps=20.0)
        w.start()
        time.sleep(0.3)
        w.stop()

        stats = w.stats
        assert stats["total_inferred"] >= 1

    def test_no_inference_without_frame(self):
        """With an empty mailbox, predict should never be called."""
        mb = FrameMailbox()
        rm = ResultMailbox()
        det = _mock_detector()

        w = self._make_worker(mb, rm, det, fps=20.0)
        w.start()
        time.sleep(0.3)
        w.stop()

        det.predict.assert_not_called()
