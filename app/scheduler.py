"""Adaptive CPU resource controller for the live inspection pipeline.

Monitors rolling system CPU with psutil and adjusts InferenceWorker FPS using
simple threshold-based step rules. No PID control, no ML — just step adjustments
with cooldown guards.

tick(rolling_cpu) is separated from the monitor loop so tests can inject exact
CPU values without real psutil measurements.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from enum import Enum
from typing import Optional, TYPE_CHECKING

import psutil

if TYPE_CHECKING:
    from app.inspection import InferenceWorker


class SchedulerState(Enum):
    NORMAL = "NORMAL"
    THROTTLED = "THROTTLED"
    OVERLOAD_PAUSED = "OVERLOAD_PAUSED"
    RECOVERING = "RECOVERING"


class SystemMonitor:
    """Lightweight CPU/RAM sampler with bounded rolling window.

    Call sample() approximately once per second from the scheduler loop.
    Primes psutil counters on construction so the first sample is non-zero.
    Monitors only this Python process (single-process monolith assumption).
    """

    def __init__(self, window: int = 5) -> None:
        self._window = window
        self._samples: deque[float] = deque(maxlen=window)
        self._proc = psutil.Process()
        self._cores = psutil.cpu_count(logical=True) or 1
        self._lock = threading.Lock()
        self._last_sys_cpu = 0.0
        self._last_app_cpu = 0.0
        self._last_ram_mb = 0.0
        # Prime counters — first call returns 0.0 on Windows/Linux
        self._proc.cpu_percent(interval=None)
        psutil.cpu_percent(interval=None)

    def sample(self) -> None:
        """Take one CPU/RAM reading and append to the rolling window."""
        sys_cpu = psutil.cpu_percent(interval=None)
        app_cpu = min(100.0, self._proc.cpu_percent(interval=None) / self._cores)
        ram_mb = self._proc.memory_info().rss / 1e6
        with self._lock:
            self._samples.append(sys_cpu)
            self._last_sys_cpu = sys_cpu
            self._last_app_cpu = app_cpu
            self._last_ram_mb = ram_mb

    @property
    def rolling_cpu(self) -> float:
        with self._lock:
            if not self._samples:
                return 0.0
            return sum(self._samples) / len(self._samples)

    @property
    def sys_cpu(self) -> float:
        with self._lock:
            return self._last_sys_cpu

    @property
    def app_cpu(self) -> float:
        with self._lock:
            return self._last_app_cpu

    @property
    def ram_mb(self) -> float:
        with self._lock:
            return self._last_ram_mb

    @property
    def sample_count(self) -> int:
        with self._lock:
            return len(self._samples)


class AdaptiveScheduler:
    """Simple threshold-based FPS step controller.

    Rules:
      B — ≥2 samples > pressure_pct  → downshift 25%
      C — ≥3 samples > overload_pct  → pause if already at min_fps, else downshift
      D — ≥5 samples < recovery_pct  → resume / upshift +0.5 FPS
      E — cooldown_seconds between normal adjustments
      F — background load beyond app control: stay paused, keep health monitoring

    Counters (_consecutive_*) are only written from the scheduler thread; only
    the state/throttle/time_paused fields need lock protection for external reads.
    """

    def __init__(
        self,
        inference_worker: "InferenceWorker",
        min_fps: float = 3.0,
        max_fps: float = 5.0,
        initial_fps: float = 3.0,
        pressure_pct: float = 45.0,
        overload_pct: float = 50.0,
        recovery_pct: float = 30.0,
        cooldown_seconds: float = 3.0,
        downshift_samples: int = 2,
        overload_samples: int = 3,
        recovery_samples: int = 5,
        sample_interval: float = 1.0,
        monitor: Optional[SystemMonitor] = None,
    ) -> None:
        self._worker = inference_worker
        self._min_fps = min_fps
        self._max_fps = max_fps
        self._initial_fps = initial_fps
        self._pressure_pct = pressure_pct
        self._overload_pct = overload_pct
        self._recovery_pct = recovery_pct
        self._cooldown = cooldown_seconds
        self._downshift_n = downshift_samples
        self._overload_n = overload_samples
        self._recovery_n = recovery_samples
        self._sample_interval = sample_interval
        self._monitor = monitor

        # Protected by _lock (read from outside threads)
        self._state = SchedulerState.NORMAL
        self._state_reason = ""
        self._throttle_events = 0
        self._time_paused_seconds = 0.0
        self._pause_start: Optional[float] = None
        self._lock = threading.Lock()

        # Scheduler-thread-only counters (no lock needed)
        self._consecutive_pressure = 0
        self._consecutive_overload = 0
        self._consecutive_recovery = 0
        self._last_adjust_time = 0.0

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    # ------------------------------------------------------------------ public

    @property
    def state(self) -> SchedulerState:
        with self._lock:
            return self._state

    @property
    def state_reason(self) -> str:
        with self._lock:
            return self._state_reason

    @property
    def throttle_events(self) -> int:
        with self._lock:
            return self._throttle_events

    @property
    def time_paused_seconds(self) -> float:
        with self._lock:
            if self._pause_start is not None:
                return self._time_paused_seconds + (time.monotonic() - self._pause_start)
            return self._time_paused_seconds

    def start(self) -> None:
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run, daemon=True, name="adaptive-scheduler"
        )
        self._thread.start()

    def stop(self, timeout: float = 3.0) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
        # Ensure inference worker is not left paused
        self._worker.resume_inference()

    # --------------------------------------------------- tick (testable core)

    def tick(self, rolling_cpu: float) -> None:
        """Process one CPU reading; adjust FPS or pause/resume as needed.

        Separated from the monitor loop so tests can inject exact values.
        Must only be called from the scheduler thread (or directly in tests).
        """
        now = time.monotonic()
        cooldown_ok = (now - self._last_adjust_time) >= self._cooldown

        with self._lock:
            state = self._state

        if state == SchedulerState.OVERLOAD_PAUSED:
            if rolling_cpu < self._recovery_pct:
                self._consecutive_recovery += 1
                if self._consecutive_recovery >= self._recovery_n:
                    self._do_resume()
            else:
                self._consecutive_recovery = 0
            return

        if rolling_cpu > self._overload_pct:
            self._consecutive_overload += 1
            self._consecutive_pressure += 1
            self._consecutive_recovery = 0
            if self._consecutive_overload >= self._overload_n:
                current_fps = self._worker.get_target_fps()
                if current_fps <= self._min_fps:
                    self._do_pause("Sustained CPU budget violation")
                elif cooldown_ok:
                    self._do_downshift(current_fps)
        elif rolling_cpu > self._pressure_pct:
            self._consecutive_overload = 0
            self._consecutive_pressure += 1
            self._consecutive_recovery = 0
            if self._consecutive_pressure >= self._downshift_n and cooldown_ok:
                self._do_downshift(self._worker.get_target_fps())
        else:
            self._consecutive_overload = 0
            self._consecutive_pressure = 0
            if rolling_cpu < self._recovery_pct:
                self._consecutive_recovery += 1
                if self._consecutive_recovery >= self._recovery_n and cooldown_ok:
                    self._do_upshift(self._worker.get_target_fps())
            else:
                self._consecutive_recovery = 0

    # -------------------------------------------------- state transitions

    def _do_downshift(self, current_fps: float) -> None:
        new_fps = max(self._min_fps, current_fps * 0.75)
        if new_fps >= current_fps - 0.05:
            return  # already at or near minimum; nothing meaningful to do
        self._worker.set_target_fps(new_fps)
        with self._lock:
            self._state = SchedulerState.THROTTLED
            self._state_reason = (
                f"CPU pressure — reduced {current_fps:.1f} → {new_fps:.1f} FPS"
            )
            self._throttle_events += 1
            self._consecutive_pressure = 0
        self._last_adjust_time = time.monotonic()

    def _do_upshift(self, current_fps: float) -> None:
        new_fps = min(self._max_fps, current_fps + 0.5)
        if new_fps <= current_fps + 0.05:
            return  # already at maximum
        self._worker.set_target_fps(new_fps)
        with self._lock:
            if new_fps >= self._initial_fps and self._state in (
                SchedulerState.THROTTLED, SchedulerState.RECOVERING
            ):
                self._state = SchedulerState.NORMAL
                self._state_reason = "Recovered to initial FPS"
            else:
                self._state_reason = f"Upshifted to {new_fps:.1f} FPS"
            self._consecutive_recovery = 0
        self._last_adjust_time = time.monotonic()

    def _do_pause(self, reason: str) -> None:
        with self._lock:
            if self._state == SchedulerState.OVERLOAD_PAUSED:
                return
            self._state = SchedulerState.OVERLOAD_PAUSED
            self._state_reason = reason
            self._consecutive_overload = 0
            self._consecutive_recovery = 0
            self._pause_start = time.monotonic()
        self._worker.pause_inference()

    def _do_resume(self) -> None:
        with self._lock:
            if self._pause_start is not None:
                self._time_paused_seconds += time.monotonic() - self._pause_start
                self._pause_start = None
            self._state = SchedulerState.RECOVERING
            self._state_reason = "Resumed at minimum FPS after CPU recovery"
            self._consecutive_recovery = 0
            self._consecutive_pressure = 0
            self._consecutive_overload = 0
        self._worker.resume_inference()
        self._worker.set_target_fps(self._min_fps)
        self._last_adjust_time = time.monotonic()

    # -------------------------------------------------- monitor loop

    def _run(self) -> None:
        while not self._stop_event.is_set():
            self._stop_event.wait(timeout=self._sample_interval)
            if self._stop_event.is_set():
                break
            if self._monitor is not None:
                self._monitor.sample()
                self.tick(self._monitor.rolling_cpu)
