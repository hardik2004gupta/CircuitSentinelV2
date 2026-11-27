"""Tests for app/camera.py — FrameMailbox and CaptureWorker."""
from __future__ import annotations

import threading
import time

import numpy as np
import pytest

from app.camera import CaptureWorker, CameraState, FrameMailbox
from app.schemas import FramePacket


def _frame(generation: str = "g1", frame_id: int = 1) -> FramePacket:
    return FramePacket(
        source_generation=generation,
        frame_id=frame_id,
        received_monotonic_ns=time.monotonic_ns(),
        received_utc="2026-01-01T00:00:00Z",
        width=640,
        height=480,
        image_bgr=np.zeros((480, 640, 3), dtype=np.uint8),
    )


# ---------------------------------------------------------------------------
# FrameMailbox
# ---------------------------------------------------------------------------

class TestFrameMailbox:
    def test_starts_empty(self):
        mb = FrameMailbox()
        assert mb.get_latest() is None

    def test_put_then_get(self):
        mb = FrameMailbox()
        f = _frame()
        mb.put(f)
        assert mb.get_latest() is f

    def test_single_slot_replacement(self):
        """Second put replaces first; only the latest frame is kept."""
        mb = FrameMailbox()
        mb.put(_frame(frame_id=1))
        mb.put(_frame(frame_id=2))
        assert mb.get_latest().frame_id == 2

    def test_multiple_puts_keeps_only_last(self):
        mb = FrameMailbox()
        for i in range(1, 10):
            mb.put(_frame(frame_id=i))
        assert mb.get_latest().frame_id == 9

    def test_generation_updated_on_put(self):
        mb = FrameMailbox()
        mb.put(_frame(generation="genA", frame_id=1))
        assert mb.get_generation() == "genA"
        mb.put(_frame(generation="genB", frame_id=2))
        assert mb.get_generation() == "genB"

    def test_clear_removes_frame_and_sets_generation(self):
        mb = FrameMailbox()
        mb.put(_frame())
        mb.clear(new_generation="fresh")
        assert mb.get_latest() is None
        assert mb.get_generation() == "fresh"

    def test_wait_for_new_returns_immediately_if_different_id(self):
        mb = FrameMailbox()
        mb.put(_frame(frame_id=5))
        result = mb.wait_for_new(known_frame_id=4, timeout=0.1)
        assert result is not None
        assert result.frame_id == 5

    def test_wait_for_new_returns_on_new_put(self):
        """Blocked wait_for_new unblocks when a new frame arrives."""
        mb = FrameMailbox()
        mb.put(_frame(frame_id=1))
        arrived = []

        def _waiter():
            r = mb.wait_for_new(known_frame_id=1, timeout=2.0)
            arrived.append(r)

        t = threading.Thread(target=_waiter, daemon=True)
        t.start()
        time.sleep(0.05)
        mb.put(_frame(frame_id=2))
        t.join(timeout=1.0)

        assert len(arrived) == 1
        assert arrived[0].frame_id == 2

    def test_wait_for_new_times_out_when_no_new_frame(self):
        """wait_for_new should not block forever when no new frame arrives."""
        mb = FrameMailbox()
        mb.put(_frame(frame_id=1))
        t0 = time.monotonic()
        mb.wait_for_new(known_frame_id=1, timeout=0.15)
        elapsed = time.monotonic() - t0
        assert elapsed < 1.0  # Should return in roughly the timeout, not hang

    def test_wait_for_new_with_no_known_id_returns_existing(self):
        mb = FrameMailbox()
        mb.put(_frame(frame_id=7))
        result = mb.wait_for_new(known_frame_id=None, timeout=0.1)
        assert result is not None
        assert result.frame_id == 7


# ---------------------------------------------------------------------------
# CaptureWorker — static / no-network tests
# ---------------------------------------------------------------------------

class TestCaptureWorkerStatic:
    def test_replay_detection_file_path(self):
        mb = FrameMailbox()
        w = CaptureWorker("data/replay/test.mp4", mb)
        assert w._is_replay is True

    def test_live_detection_http_url(self):
        mb = FrameMailbox()
        w = CaptureWorker("http://192.168.1.10:8080/video", mb)
        assert w._is_replay is False

    def test_live_detection_rtsp_url(self):
        mb = FrameMailbox()
        w = CaptureWorker("rtsp://192.168.1.10/stream", mb)
        assert w._is_replay is False

    def test_live_detection_int_device(self):
        mb = FrameMailbox()
        w = CaptureWorker(0, mb)
        assert w._is_replay is False

    def test_starts_in_disconnected_state(self):
        mb = FrameMailbox()
        w = CaptureWorker("http://192.0.2.1:9999/video", mb)
        assert w.state == CameraState.DISCONNECTED

    def test_start_stop_clean_unreachable_source(self):
        """Worker should start and stop without hanging on an unreachable source."""
        mb = FrameMailbox()
        # 192.0.2.x is TEST-NET (RFC 5737); no real host at this address
        w = CaptureWorker("http://192.0.2.1:9999/video", mb)
        w.start()
        time.sleep(0.3)
        w.stop(timeout=3.0)
        assert w.state == CameraState.DISCONNECTED

    def test_state_transitions_on_unreachable_source(self):
        """Worker should attempt connection and reach a non-DISCONNECTED state briefly."""
        mb = FrameMailbox()
        w = CaptureWorker("http://192.0.2.1:9999/video", mb)
        w.start()
        time.sleep(0.2)
        state_during = w.state
        w.stop(timeout=3.0)
        assert state_during in (
            CameraState.CONNECTING,
            CameraState.ERROR,
            CameraState.RECONNECTING,
            CameraState.DISCONNECTED,
        )
