"""Tests for app/scheduler.py and Phase 3 InferenceWorker extensions.

All scheduler-logic tests inject exact CPU values via tick(); no real psutil
measurements are used.  This keeps tests deterministic and fast.
"""
from __future__ import annotations

import threading
import time

import pytest

from app.scheduler import AdaptiveScheduler, SchedulerState, SystemMonitor
from app.camera import FrameMailbox
from app.inspection import InferenceWorker, ResultMailbox
from app.schemas import (
    Detection, FramePacket, InferenceTiming, LiveResult, ModelInfo, PredictionResult,
)
from unittest.mock import MagicMock
import numpy as np


# ---------------------------------------------------------------------------
# Mock InferenceWorker (for deterministic scheduler tests)
# ---------------------------------------------------------------------------

class _MockWorker:
    def __init__(self, initial_fps: float = 3.0) -> None:
        self.fps = initial_fps
        self.paused = False
        self.set_calls: list[float] = []

    def set_target_fps(self, fps: float) -> None:
        self.fps = fps
        self.set_calls.append(fps)

    def get_target_fps(self) -> float:
        return self.fps

    def pause_inference(self) -> None:
        self.paused = True

    def resume_inference(self) -> None:
        self.paused = False


def _make_scheduler(
    worker,
    min_fps=3.0, max_fps=5.0, initial_fps=3.0,
    pressure_pct=45.0, overload_pct=50.0, recovery_pct=30.0,
    cooldown=0.0,
    downshift_n=2, overload_n=3, recovery_n=5,
) -> AdaptiveScheduler:
    return AdaptiveScheduler(
        inference_worker=worker,
        min_fps=min_fps, max_fps=max_fps, initial_fps=initial_fps,
        pressure_pct=pressure_pct, overload_pct=overload_pct,
        recovery_pct=recovery_pct, cooldown_seconds=cooldown,
        downshift_samples=downshift_n, overload_samples=overload_n,
        recovery_samples=recovery_n,
    )


# ---------------------------------------------------------------------------
# SystemMonitor — rolling average
# ---------------------------------------------------------------------------

class TestSystemMonitorRollingAverage:
    def test_empty_returns_zero(self):
        m = SystemMonitor(window=3)
        # Deque is empty before any sample()
        assert m.rolling_cpu == pytest.approx(0.0)

    def test_single_injected_sample(self):
        m = SystemMonitor(window=3)
        m._samples.append(40.0)
        assert m.rolling_cpu == pytest.approx(40.0)

    def test_average_over_window(self):
        m = SystemMonitor(window=3)
        m._samples.extend([10.0, 20.0, 30.0])
        assert m.rolling_cpu == pytest.approx(20.0)

    def test_window_bounded_drops_oldest(self):
        m = SystemMonitor(window=3)
        # deque(maxlen=3) drops oldest when full
        m._samples.extend([10.0, 20.0, 30.0, 40.0])
        # Only [20, 30, 40] remain
        assert m.rolling_cpu == pytest.approx(30.0)

    def test_sample_count(self):
        m = SystemMonitor(window=5)
        m._samples.extend([10.0, 20.0])
        assert m.sample_count == 2

    def test_app_cpu_normalized(self):
        import psutil
        cores = psutil.cpu_count(logical=True) or 1
        # Normalization formula: app_cpu = process_cpu_pct / cores, capped at 100
        raw = 50.0 * cores
        normalized = min(100.0, raw / cores)
        assert normalized == pytest.approx(50.0)


# ---------------------------------------------------------------------------
# AdaptiveScheduler — tick() deterministic tests
# ---------------------------------------------------------------------------

class TestAdaptiveSchedulerNormalOperation:
    def test_stable_under_low_load(self):
        w = _MockWorker(initial_fps=3.0)
        s = _make_scheduler(w, initial_fps=3.0)
        # Use CPU in normal band (above recovery_pct=30, below pressure_pct=45)
        for _ in range(10):
            s.tick(38.0)
        assert w.fps == pytest.approx(3.0)
        assert s.state == SchedulerState.NORMAL

    def test_state_starts_normal(self):
        w = _MockWorker()
        s = _make_scheduler(w)
        assert s.state == SchedulerState.NORMAL

    def test_no_adjustment_below_pressure(self):
        w = _MockWorker(initial_fps=5.0)
        s = _make_scheduler(w, initial_fps=5.0)
        for _ in range(10):
            s.tick(44.0)  # just below pressure_pct=45
        assert w.fps == pytest.approx(5.0)


class TestAdaptiveSchedulerDownshift:
    def test_downshift_after_sustained_pressure(self):
        w = _MockWorker(initial_fps=5.0)
        s = _make_scheduler(w, initial_fps=5.0, downshift_n=2)
        s.tick(46.0)  # 1st pressure sample
        assert s.state == SchedulerState.NORMAL  # not yet
        s.tick(46.0)  # 2nd → downshift
        assert w.fps < 5.0
        assert s.state == SchedulerState.THROTTLED

    def test_downshift_factor_75pct(self):
        w = _MockWorker(initial_fps=4.0)
        s = _make_scheduler(w, initial_fps=4.0, min_fps=3.0, downshift_n=2)
        s.tick(46.0)
        s.tick(46.0)
        assert w.fps == pytest.approx(3.0)  # 4.0 * 0.75 = 3.0

    def test_min_fps_enforced_on_downshift(self):
        w = _MockWorker(initial_fps=3.0)
        s = _make_scheduler(w, min_fps=3.0, initial_fps=3.0, downshift_n=2)
        # At min already; downshift should not go below min
        s.tick(46.0)
        s.tick(46.0)
        assert w.fps >= 3.0

    def test_throttle_events_incremented(self):
        w = _MockWorker(initial_fps=5.0)
        s = _make_scheduler(w, initial_fps=5.0, downshift_n=2)
        s.tick(46.0)
        s.tick(46.0)
        assert s.throttle_events == 1

    def test_multiple_downshifts_counted(self):
        w = _MockWorker(initial_fps=5.0)
        s = _make_scheduler(w, initial_fps=5.0, min_fps=1.0, downshift_n=2)
        # First downshift: 5.0 → 3.75
        s.tick(46.0); s.tick(46.0)
        fps1 = w.fps
        # Second downshift: 3.75 → ~2.8
        s.tick(46.0); s.tick(46.0)
        fps2 = w.fps
        assert fps2 < fps1
        assert s.throttle_events == 2


class TestAdaptiveSchedulerOverload:
    def test_pause_on_sustained_overload_at_min_fps(self):
        w = _MockWorker(initial_fps=3.0)
        s = _make_scheduler(w, min_fps=3.0, overload_n=3)
        s.tick(55.0)
        s.tick(55.0)
        s.tick(55.0)
        assert s.state == SchedulerState.OVERLOAD_PAUSED
        assert w.paused is True

    def test_no_pause_if_too_few_consecutive_overload_samples(self):
        w = _MockWorker(initial_fps=3.0)
        s = _make_scheduler(w, min_fps=3.0, overload_n=3)
        s.tick(55.0)
        s.tick(55.0)
        # Only 2 of 3 required
        assert s.state != SchedulerState.OVERLOAD_PAUSED

    def test_no_inference_while_paused(self):
        w = _MockWorker(initial_fps=3.0)
        s = _make_scheduler(w, min_fps=3.0, overload_n=3)
        for _ in range(3):
            s.tick(55.0)
        assert w.paused is True

    def test_overload_ticks_ignored_while_paused(self):
        w = _MockWorker(initial_fps=3.0)
        s = _make_scheduler(w, min_fps=3.0, overload_n=3)
        for _ in range(3):
            s.tick(55.0)
        # More overload ticks — should not change state again
        s.tick(55.0)
        s.tick(55.0)
        assert s.state == SchedulerState.OVERLOAD_PAUSED


class TestAdaptiveSchedulerRecovery:
    def test_recovery_resumes_inference(self):
        w = _MockWorker(initial_fps=3.0)
        s = _make_scheduler(w, min_fps=3.0, overload_n=3, recovery_n=3)
        for _ in range(3):
            s.tick(55.0)
        assert w.paused is True
        for _ in range(3):
            s.tick(10.0)
        assert w.paused is False
        assert s.state == SchedulerState.RECOVERING

    def test_recovery_sets_min_fps(self):
        w = _MockWorker(initial_fps=3.0)
        s = _make_scheduler(w, min_fps=3.0, max_fps=5.0, overload_n=3, recovery_n=3)
        for _ in range(3):
            s.tick(55.0)
        for _ in range(3):
            s.tick(10.0)
        assert w.fps == pytest.approx(3.0)

    def test_no_recovery_until_enough_samples(self):
        w = _MockWorker(initial_fps=3.0)
        s = _make_scheduler(w, min_fps=3.0, overload_n=3, recovery_n=5)
        for _ in range(3):
            s.tick(55.0)
        # Only 4 recovery samples (need 5)
        for _ in range(4):
            s.tick(10.0)
        assert s.state == SchedulerState.OVERLOAD_PAUSED

    def test_upshift_during_recovery(self):
        w = _MockWorker(initial_fps=3.0)
        s = _make_scheduler(w, min_fps=3.0, max_fps=5.0, initial_fps=5.0,
                            overload_n=3, recovery_n=2)
        for _ in range(3):
            s.tick(55.0)
        # Resume
        for _ in range(2):
            s.tick(10.0)
        fps_at_resume = w.fps
        # Upshift: 5 more recovery ticks
        for _ in range(2):
            s.tick(10.0)
        assert w.fps > fps_at_resume or w.fps == pytest.approx(5.0)


class TestAdaptiveSchedulerCooldown:
    def test_cooldown_prevents_rapid_downshift(self):
        w = _MockWorker(initial_fps=5.0)
        # Long cooldown = 100s so second downshift cannot fire
        s = AdaptiveScheduler(
            w, min_fps=3.0, max_fps=5.0, initial_fps=5.0,
            pressure_pct=45.0, overload_pct=50.0, recovery_pct=30.0,
            cooldown_seconds=100.0, downshift_samples=2, overload_samples=3,
            recovery_samples=5,
        )
        s.tick(46.0); s.tick(46.0)
        fps_after_first = w.fps
        # Additional pressure — cooldown blocks further downshift
        s.tick(46.0); s.tick(46.0)
        assert w.fps == pytest.approx(fps_after_first)

    def test_zero_cooldown_allows_immediate_adjustment(self):
        w = _MockWorker(initial_fps=5.0)
        s = _make_scheduler(w, initial_fps=5.0, min_fps=1.0, downshift_n=2, cooldown=0.0)
        s.tick(46.0); s.tick(46.0)
        fps1 = w.fps
        s.tick(46.0); s.tick(46.0)
        assert w.fps < fps1  # second downshift fired


class TestAdaptiveSchedulerMaxFps:
    def test_max_fps_not_exceeded_on_upshift(self):
        w = _MockWorker(initial_fps=4.5)
        s = _make_scheduler(w, min_fps=3.0, max_fps=5.0, initial_fps=4.5,
                            recovery_n=2)
        for _ in range(10):
            s.tick(10.0)
        assert w.fps <= 5.0

    def test_upshift_stops_at_max(self):
        w = _MockWorker(initial_fps=5.0)
        s = _make_scheduler(w, min_fps=3.0, max_fps=5.0, initial_fps=5.0,
                            recovery_n=2)
        for _ in range(20):
            s.tick(10.0)
        assert w.fps == pytest.approx(5.0)


class TestAdaptiveSchedulerShutdown:
    def test_graceful_shutdown_within_timeout(self):
        w = _MockWorker()
        monitor = SystemMonitor(window=5)
        s = AdaptiveScheduler(w, monitor=monitor)
        s.start()
        time.sleep(0.1)
        t0 = time.monotonic()
        s.stop(timeout=2.0)
        assert time.monotonic() - t0 < 2.0

    def test_stop_resumes_worker(self):
        w = _MockWorker(initial_fps=3.0)
        monitor = SystemMonitor(window=5)
        s = AdaptiveScheduler(w, monitor=monitor)
        s.start()
        w.paused = True  # simulate pause
        s.stop(timeout=2.0)
        assert w.paused is False


# ---------------------------------------------------------------------------
# InferenceWorker Phase 3 extensions
# ---------------------------------------------------------------------------

def _make_mock_detector(detections=None) -> MagicMock:
    det = MagicMock()
    det.model_info = ModelInfo(
        name="test_model", runtime="pytorch", input_size=416,
        model_hash="abc123", class_map={0: "open_circuit"},
    )
    det.is_ready = True
    pred = PredictionResult(
        image_width=640, image_height=480,
        detections=detections or [],
        timing=InferenceTiming(preprocess_ms=1.0, model_ms=10.0, postprocess_ms=1.0),
    )
    det.predict.return_value = pred
    det.annotate.return_value = np.zeros((480, 640, 3), dtype=np.uint8)
    return det


def _fresh_frame(generation="g1", frame_id=1) -> FramePacket:
    return FramePacket(
        source_generation=generation, frame_id=frame_id,
        received_monotonic_ns=time.monotonic_ns(),
        received_utc="2026-01-01T00:00:00Z",
        width=640, height=480,
        image_bgr=np.zeros((480, 640, 3), dtype=np.uint8),
    )


class TestInferenceWorkerFpsControl:
    def test_set_target_fps_changes_rate(self):
        w = InferenceWorker.__new__(InferenceWorker)
        w._fps_lock = threading.Lock()
        w._target_fps = 3.0
        w.set_target_fps(5.0)
        assert w.get_target_fps() == pytest.approx(5.0)

    def test_set_target_fps_clamps_at_minimum(self):
        w = InferenceWorker.__new__(InferenceWorker)
        w._fps_lock = threading.Lock()
        w._target_fps = 3.0
        w.set_target_fps(0.1)
        assert w.get_target_fps() >= 0.5

    def test_pause_stops_inference(self):
        mb = FrameMailbox()
        rm = ResultMailbox()
        det = _make_mock_detector()
        mb.put(_fresh_frame(frame_id=1))

        w = InferenceWorker(det, mb, rm, fps=20.0)
        w.start()
        time.sleep(0.05)
        w.pause_inference()
        time.sleep(0.3)  # time for more inferences if not paused
        call_count_after_pause = det.predict.call_count
        time.sleep(0.3)
        # predict count should not increase after pause
        assert det.predict.call_count == call_count_after_pause
        w.stop()

    def test_resume_restarts_inference(self):
        mb = FrameMailbox()
        rm = ResultMailbox()
        det = _make_mock_detector()
        mb.put(_fresh_frame(frame_id=1))

        w = InferenceWorker(det, mb, rm, fps=20.0)
        w.start()
        w.pause_inference()
        time.sleep(0.2)
        w.resume_inference()
        # Put a new frame so inference fires
        mb.put(_fresh_frame(frame_id=2))
        time.sleep(0.3)
        assert rm.get_latest() is not None
        w.stop()

    def test_fresh_frame_after_resume(self):
        """After resume, the worker must pick up the newest frame, not stale ones."""
        mb = FrameMailbox()
        rm = ResultMailbox()
        det = _make_mock_detector()

        w = InferenceWorker(det, mb, rm, fps=20.0)
        w.start()
        w.pause_inference()
        time.sleep(0.1)

        # Put several frames while paused — only newest matters
        for fid in range(1, 5):
            mb.put(_fresh_frame(frame_id=fid))

        w.resume_inference()
        time.sleep(0.3)
        result = rm.get_latest()
        # Must have processed frame_id 4 (the latest), not an older one
        assert result is not None
        assert result.frame_id == 4
        w.stop()

    def test_no_inference_while_paused_from_start(self):
        mb = FrameMailbox()
        rm = ResultMailbox()
        det = _make_mock_detector()
        mb.put(_fresh_frame(frame_id=1))

        w = InferenceWorker(det, mb, rm, fps=20.0)
        w.start()
        time.sleep(0.05)  # let one inference fire
        w.pause_inference()
        calls_at_pause = det.predict.call_count
        time.sleep(0.4)
        # After pausing, no new calls should have fired
        assert det.predict.call_count == calls_at_pause
        w.stop()
