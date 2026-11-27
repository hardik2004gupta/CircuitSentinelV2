"""Camera acquisition worker: connects to a source, reads frames, publishes to FrameMailbox."""
from __future__ import annotations

import threading
import time
import uuid
from enum import Enum
from typing import Optional, Union

import cv2
import numpy as np

from app.schemas import FramePacket


class CameraState(Enum):
    DISCONNECTED = "DISCONNECTED"
    CONNECTING = "CONNECTING"
    STREAMING = "STREAMING"
    RECONNECTING = "RECONNECTING"
    ERROR = "ERROR"


_BACKOFF_STEPS = (1, 2, 4, 8, 10)  # seconds between reconnect attempts


class FrameMailbox:
    """Single-slot latest-frame mailbox. Thread-safe.

    Producer (CaptureWorker) calls put(); consumer (InferenceWorker) calls get_latest()
    or wait_for_new(). Only the most recent frame is kept — older ones are overwritten.
    """

    def __init__(self) -> None:
        self._cond = threading.Condition(threading.Lock())
        self._frame: Optional[FramePacket] = None
        self._generation: str = ""

    def put(self, frame: FramePacket) -> None:
        with self._cond:
            self._frame = frame
            self._generation = frame.source_generation
            self._cond.notify_all()

    def get_latest(self) -> Optional[FramePacket]:
        with self._cond:
            return self._frame

    def get_generation(self) -> str:
        with self._cond:
            return self._generation

    def wait_for_new(self, known_frame_id: Optional[int], timeout: float = 1.0) -> Optional[FramePacket]:
        """Block until a frame with an ID different from known_frame_id arrives, or timeout.

        Returns the latest frame (which may still be the same ID if timeout expires).
        """
        deadline = time.monotonic() + timeout
        with self._cond:
            while True:
                if self._frame is not None:
                    if known_frame_id is None or self._frame.frame_id != known_frame_id:
                        return self._frame
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return self._frame
                self._cond.wait(timeout=min(remaining, 0.1))
        return None  # unreachable, satisfies type checker

    def clear(self, new_generation: str = "") -> None:
        with self._cond:
            self._frame = None
            self._generation = new_generation
            self._cond.notify_all()


class CaptureWorker:
    """Reads frames from a camera/video source and publishes to a FrameMailbox.

    Supported source types:
    - int: webcam device index (e.g. 0)
    - str starting with http/rtsp: live network MJPEG stream
    - other str: local video file (replayed at approximately original FPS)

    For network sources, exponential reconnect backoff is applied.
    For file replay, end-of-file stops the worker without reconnection.

    Windows / OpenCV timeout note: CAP_PROP_READ_TIMEOUT_MSEC is passed to the FFMPEG
    backend, which should prevent indefinite blocking on stale network streams. If the
    backend does not honour it, the stale-frame watchdog within _run() will trigger
    reconnection — but cap.read() may still block until the OS TCP timeout, keeping the
    worker thread alive. The worker thread is daemonised so the process can still exit.
    """

    def __init__(
        self,
        source: Union[int, str],
        mailbox: FrameMailbox,
        width: int = 1280,
        height: int = 720,
        fps: int = 15,
        stale_frame_seconds: float = 2.0,
    ) -> None:
        self._source = source
        self._mailbox = mailbox
        self._width = width
        self._height = height
        self._fps = fps
        self._stale_frame_seconds = stale_frame_seconds

        self._stop_event = threading.Event()
        self._state = CameraState.DISCONNECTED
        self._state_lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._frame_id = 0
        self._is_replay = self._detect_replay(source)

    @staticmethod
    def _detect_replay(source: Union[int, str]) -> bool:
        if isinstance(source, int):
            return False
        s = str(source)
        return not (s.startswith("http") or s.startswith("rtsp"))

    @property
    def state(self) -> CameraState:
        with self._state_lock:
            return self._state

    def _set_state(self, state: CameraState) -> None:
        with self._state_lock:
            self._state = state

    def start(self) -> None:
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run, daemon=True, name="capture-worker"
        )
        self._thread.start()

    def stop(self, timeout: float = 3.0) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
        self._set_state(CameraState.DISCONNECTED)

    def _run(self) -> None:
        backoff_idx = 0

        while not self._stop_event.is_set():
            generation = uuid.uuid4().hex[:8]
            self._mailbox.clear(generation)
            self._set_state(CameraState.CONNECTING)

            cap = self._open_capture()
            if cap is None:
                self._set_state(CameraState.ERROR)
                wait = _BACKOFF_STEPS[min(backoff_idx, len(_BACKOFF_STEPS) - 1)]
                backoff_idx = min(backoff_idx + 1, len(_BACKOFF_STEPS) - 1)
                self._stop_event.wait(timeout=wait)
                self._set_state(CameraState.RECONNECTING)
                continue

            self._set_state(CameraState.STREAMING)
            backoff_idx = 0
            self._frame_id = 0
            last_frame_mono = time.monotonic()
            replay_interval = 1.0 / max(1.0, float(self._fps))

            while not self._stop_event.is_set():
                if self._is_replay:
                    elapsed = time.monotonic() - last_frame_mono
                    wait = replay_interval - elapsed
                    if wait > 0:
                        self._stop_event.wait(timeout=wait)
                        if self._stop_event.is_set():
                            break

                ok, frame = cap.read()
                now_ns = time.monotonic_ns()
                now_utc = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

                if not ok or frame is None:
                    if self._is_replay:
                        self._set_state(CameraState.DISCONNECTED)
                        break
                    # Network/webcam drop: check stale watchdog
                    if time.monotonic() - last_frame_mono >= self._stale_frame_seconds:
                        self._set_state(CameraState.RECONNECTING)
                        break
                    continue

                last_frame_mono = time.monotonic()
                self._frame_id += 1
                h, w = frame.shape[:2]

                packet = FramePacket(
                    source_generation=generation,
                    frame_id=self._frame_id,
                    received_monotonic_ns=now_ns,
                    received_utc=now_utc,
                    width=w,
                    height=h,
                    image_bgr=frame,  # fresh ndarray from cap.read()
                )
                self._mailbox.put(packet)

            cap.release()

            if self._is_replay:
                break  # no reconnect for files

            if not self._stop_event.is_set():
                self._set_state(CameraState.RECONNECTING)
                wait = _BACKOFF_STEPS[min(backoff_idx, len(_BACKOFF_STEPS) - 1)]
                backoff_idx = min(backoff_idx + 1, len(_BACKOFF_STEPS) - 1)
                self._stop_event.wait(timeout=wait)

        self._set_state(CameraState.DISCONNECTED)

    def _open_capture(self) -> Optional[cv2.VideoCapture]:
        try:
            if isinstance(self._source, int):
                cap = cv2.VideoCapture(self._source)
            else:
                cap = cv2.VideoCapture(str(self._source))

            if not cap.isOpened():
                return None

            if not self._is_replay:
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, self._width)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self._height)
                cap.set(cv2.CAP_PROP_FPS, self._fps)
                # Request read timeout from FFMPEG backend (ignored by other backends)
                cap.set(cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000)
                cap.set(cv2.CAP_PROP_READ_TIMEOUT_MSEC, 3000)

            # Verify at least one frame is deliverable
            ok, test_frame = cap.read()
            if not ok or test_frame is None:
                cap.release()
                return None

            return cap
        except Exception:
            return None
