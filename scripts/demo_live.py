"""Minimal live PCB defect detection diagnostic viewer.

Usage examples:
  # Fixed-rate — laptop webcam
  python -m scripts.demo_live --source 0 --fps 3 --mode fixed

  # Adaptive — laptop webcam (recommended MVP profile)
  python -m scripts.demo_live --source 0 --fps 3 --mode adaptive --max-fps 5

  # Phase 4 — quality gate + temporal consistency
  python -m scripts.demo_live --source 0 --fps 3 --mode adaptive --max-fps 5 --enable-quality

  # Phase 4 — confirm framing at startup (headless)
  python -m scripts.demo_live --source 0 --fps 3 --enable-quality --confirm-framing --headless --duration 45

  # Phase 4 — quality gate overridden (still assesses, doesn't block)
  python -m scripts.demo_live --source 0 --fps 3 --enable-quality --disable-quality-gate

  # Headless adaptive benchmark (auto-exits, saves JSON)
  python -m scripts.demo_live --source 0 --fps 3 --mode adaptive --max-fps 5 --headless --duration 45

  # Benchmark with controlled background CPU load
  python -m scripts.demo_live --source 0 --fps 3 --mode adaptive --max-fps 5 --headless --duration 45 --bg-load 2

Keyboard controls (GUI window):
  Q / Esc  — exit
  R        — raw camera view
  D        — annotated detection view (default)
  S        — save current annotated result
  F        — confirm PCB framing (Phase 4)
  N        — new PCB / reset temporal history (Phase 4)
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from collections import deque
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
import psutil

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.camera import CaptureWorker, CameraState, FrameMailbox
from app.detector import PCBDetector
from app.inspection import InferenceWorker, ResultMailbox
from app.quality import QualityGate
from app.reliability import TemporalTracker
from app.scheduler import AdaptiveScheduler, SchedulerState, SystemMonitor
from app.config import load_settings
from app.evidence import BackgroundWriter, EvidenceManager
from app.inspection import InspectionSessionManager


_FONT = cv2.FONT_HERSHEY_SIMPLEX
_COLOR_OK = (80, 200, 120)
_COLOR_WARN = (60, 170, 240)
_COLOR_ERR = (60, 70, 230)
_COLOR_VERDICT_DEFECT = (60, 60, 230)
_COLOR_VERDICT_REVIEW = (60, 180, 240)
_COLOR_VERDICT_NONE = (80, 200, 120)
_COLOR_VERDICT_RECAPTURE = (60, 170, 240)
_STALE_RESULT_SECONDS = 2.0


class _RollingFPS:
    def __init__(self, window: float = 5.0) -> None:
        self._w = window
        self._times: deque[float] = deque()

    def record(self) -> None:
        now = time.monotonic()
        self._times.append(now)
        cutoff = now - self._w
        while self._times and self._times[0] < cutoff:
            self._times.popleft()

    def fps(self) -> float:
        if len(self._times) < 2:
            return 0.0
        span = self._times[-1] - self._times[0]
        return (len(self._times) - 1) / span if span > 0 else 0.0


def _parse_source(raw: str):
    return int(raw) if raw.isdigit() else raw


def _draw_overlay(frame: np.ndarray, lines: list[tuple[str, tuple]]) -> np.ndarray:
    out = frame.copy()
    y = 24
    for text, color in lines:
        cv2.putText(out, text, (8, y), _FONT, 0.52, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(out, text, (8, y), _FONT, 0.52, color, 1, cv2.LINE_AA)
        y += 22
    return out


def _save_snapshot(result, frame) -> None:
    out_dir = Path("results")
    out_dir.mkdir(exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    if result is not None:
        img_path = out_dir / f"snapshot_{ts}_annotated.jpg"
        cv2.imwrite(str(img_path), result.annotated_bgr, [cv2.IMWRITE_JPEG_QUALITY, 92])
        meta = {
            "frame_id": result.frame_id,
            "timestamp": result.frame_received_utc,
            "inference_ms": round(result.inference_timing.total_ms, 1),
            "verdict": result.verdict.value if result.verdict else None,
            "verdict_reason": result.verdict_reason,
            "inference_executed": result.inference_executed,
            "detections": [
                {"class_name": d.class_name, "confidence": round(d.confidence_raw, 4),
                 "confirmed": d.confirmed, "xyxy": [d.x1, d.y1, d.x2, d.y2]}
                for d in result.detections
            ],
        }
        (out_dir / f"snapshot_{ts}.json").write_text(json.dumps(meta, indent=2))
        print(f"Saved snapshot: {img_path}")
    elif frame is not None:
        img_path = out_dir / f"snapshot_{ts}_raw.jpg"
        cv2.imwrite(str(img_path), frame.image_bgr, [cv2.IMWRITE_JPEG_QUALITY, 92])
        print(f"Saved raw frame: {img_path}")
    else:
        print("Nothing to save.")


def _check_gui() -> bool:
    try:
        cv2.namedWindow("_gui_test", cv2.WINDOW_NORMAL)
        cv2.destroyWindow("_gui_test")
        return True
    except Exception:
        return False


def _start_bg_load(n_threads: int, stop_flag: threading.Event) -> list[threading.Thread]:
    """Spawn n CPU-bound daemon threads for controlled benchmark load."""
    threads = []
    def _busy():
        while not stop_flag.is_set():
            _ = sum(x * x for x in range(500))
    for _ in range(n_threads):
        t = threading.Thread(target=_busy, daemon=True)
        t.start()
        threads.append(t)
    return threads


def _verdict_color(verdict_str: str) -> tuple:
    if verdict_str == "DEFECT_FOUND":
        return _COLOR_VERDICT_DEFECT
    if verdict_str == "RECAPTURE_REQUIRED":
        return _COLOR_VERDICT_RECAPTURE
    if verdict_str == "REVIEW_REQUIRED":
        return _COLOR_VERDICT_REVIEW
    if verdict_str == "NO_DEFECT_OBSERVED":
        return _COLOR_VERDICT_NONE
    return _COLOR_WARN  # UNAVAILABLE


def run(args) -> None:
    source = _parse_source(args.source)
    fps = float(args.fps)
    max_fps = float(args.max_fps)
    mode = args.mode.lower()
    headless = args.headless
    duration = getattr(args, "duration", None)
    bg_load = getattr(args, "bg_load", 0)
    enable_quality = getattr(args, "enable_quality", False)
    disable_quality_gate = getattr(args, "disable_quality_gate", False)
    confirm_framing_at_start = getattr(args, "confirm_framing", False)
    board_label = getattr(args, "board_label", "") or ""
    zone_id = getattr(args, "zone", "ZONE-A") or "ZONE-A"
    enable_persistence = getattr(args, "persistence", True)

    if not headless:
        if not _check_gui():
            print("Warning: OpenCV GUI not available — running headless.")
            headless = True

    print(f"Loading model: {args.model}  ({args.runtime} @ {args.input_size}px)…")
    try:
        detector = PCBDetector(
            args.model,
            runtime=args.runtime,
            input_size=args.input_size,
            inference_threads=args.threads,
            candidate_conf=args.conf,
        )
    except Exception as e:
        print(f"ERROR: Failed to load model — {e}")
        sys.exit(1)

    info = detector.model_info
    print(
        f"Model ready: {info.name} | {info.runtime} | {info.input_size}px | "
        f"{len(info.class_map)} classes"
    )

    settings = load_settings()
    frame_mailbox = FrameMailbox()
    result_mailbox = ResultMailbox()

    # Phase 4: build quality gate and temporal tracker if requested
    quality_gate: Optional[QualityGate] = None
    temporal_tracker: Optional[TemporalTracker] = None
    if enable_quality:
        quality_gate = QualityGate(
            roi_x1=settings.roi_x1,
            roi_y1=settings.roi_y1,
            roi_x2=settings.roi_x2,
            roi_y2=settings.roi_y2,
            thumbnail_size=settings.quality_thumbnail_size,
            brightness_min=settings.brightness_min,
            brightness_max=settings.brightness_max,
            blur_threshold=settings.blur_threshold,
            glare_pixel_threshold=settings.glare_pixel_threshold,
            glare_fraction_max=settings.glare_fraction_max,
        )
        temporal_tracker = TemporalTracker(
            window=settings.temporal_window,
            confirm_n=settings.temporal_confirmation_count,
            iou_threshold=settings.temporal_iou_threshold,
            max_age_seconds=settings.temporal_max_age_seconds,
            scene_change_threshold=settings.scene_change_threshold,
        )
        gate_mode = "OVERRIDDEN" if disable_quality_gate else "ACTIVE"
        print(
            f"Phase 4 quality gate: {gate_mode}  "
            f"ROI=({settings.roi_x1},{settings.roi_y1})-({settings.roi_x2},{settings.roi_y2})"
        )

    capture = CaptureWorker(
        source, frame_mailbox,
        width=args.camera_width, height=args.camera_height,
        fps=args.camera_fps, stale_frame_seconds=2.0,
    )
    inference_worker = InferenceWorker(
        detector, frame_mailbox, result_mailbox,
        fps=fps, stale_frame_seconds=2.0,
        quality_gate=quality_gate,
        temporal_tracker=temporal_tracker,
        quality_gate_enabled=not disable_quality_gate,
        quality_gate_overridden=disable_quality_gate,
        reporting_conf=getattr(args, "reporting_conf", settings.reporting_conf),
    )

    # --- Phase 5: persistence setup ---
    writer: Optional[BackgroundWriter] = None
    evidence_mgr: Optional[EvidenceManager] = None
    session_mgr: Optional[InspectionSessionManager] = None
    if enable_persistence and settings.persistence_enabled:
        writer = BackgroundWriter(
            db_path=settings.db_path,
            evidence_dir=settings.evidence_dir,
            queue_size=settings.writer_queue_size,
            jpeg_quality=settings.jpeg_quality,
            storage_limit_mb=settings.evidence_storage_limit_mb,
        )
        writer.start()
        evidence_mgr = EvidenceManager(
            writer=writer,
            cooldown_seconds=settings.evidence_cooldown_seconds,
            auto_save=settings.auto_save_evidence,
            telemetry_enabled=settings.telemetry_persistence_enabled,
            telemetry_interval=settings.telemetry_save_interval_seconds,
        )
        model_sha = info.model_hash if info else ""
        session_mgr = InspectionSessionManager(
            writer=writer,
            inference_worker=inference_worker,
            model_sha256=model_sha,
        )
        print(f"Persistence enabled  DB={settings.db_path}")

    # --- Adaptive scheduler setup ---
    monitor: Optional[SystemMonitor] = None
    scheduler: Optional[AdaptiveScheduler] = None
    if mode == "adaptive":
        monitor = SystemMonitor(window=args.rolling_window)
        scheduler = AdaptiveScheduler(
            inference_worker=inference_worker,
            min_fps=args.min_fps,
            max_fps=max_fps,
            initial_fps=fps,
            pressure_pct=args.cpu_pressure,
            overload_pct=args.cpu_target,
            recovery_pct=args.cpu_recovery,
            cooldown_seconds=args.cooldown,
            downshift_samples=args.downshift_samples,
            overload_samples=args.overload_samples,
            recovery_samples=args.recovery_samples,
            sample_interval=args.sample_interval,
            monitor=monitor,
        )

    print(
        f"Starting pipeline: source={source!r}  mode={mode}  "
        f"fps={fps}  max_fps={max_fps}  headless={headless}"
        + ("  quality=ON" if enable_quality else "")
    )

    # Background load for benchmark
    bg_stop = threading.Event()
    if bg_load > 0:
        print(f"Starting {bg_load} background CPU load thread(s)…")
        _start_bg_load(bg_load, bg_stop)

    capture.start()
    inference_worker.start()
    if scheduler is not None:
        scheduler.start()

    if confirm_framing_at_start and enable_quality:
        inference_worker.confirm_framing()
        print("Framing confirmed at startup (--confirm-framing).")

    capture_fps_tracker = _RollingFPS()
    proc = psutil.Process()
    proc.cpu_percent(interval=None)
    psutil.cpu_percent(interval=None)
    cores = psutil.cpu_count(logical=True) or 1

    last_print = time.monotonic()
    print_interval = 2.0
    last_shown_frame_id: Optional[int] = None
    view_raw = False
    start_mono = time.monotonic()
    evidence_saved_msg: str = ""
    evidence_saved_until: float = 0.0

    normal_preview_fps = settings.preview_fps
    min_preview_fps = settings.min_preview_fps
    last_display_time = 0.0

    bm_samples: list[dict] = []

    try:
        while True:
            frame = frame_mailbox.get_latest()
            result = result_mailbox.get_latest()

            if frame is not None and frame.frame_id != last_shown_frame_id:
                capture_fps_tracker.record()
                last_shown_frame_id = frame.frame_id

            now = time.monotonic()

            if duration is not None and now - start_mono >= duration:
                break

            # --- Auto-save policy (Phase 5) ---
            if evidence_mgr is not None and result is not None and session_mgr is not None:
                sess = session_mgr.get_current_session()
                if sess is not None and not session_mgr.is_paused_by_operator:
                    evidence_mgr.try_auto_save(result, sess, zone_id)

            # --- Telemetry print ---
            if now - last_print >= print_interval:
                sched_state = scheduler.state if scheduler else None
                sched_state_str = sched_state.value if sched_state else "FIXED"
                target_fps = inference_worker.get_target_fps()
                cap_f = capture_fps_tracker.fps()
                inf_f = inference_worker.inference_fps
                sys_cpu = psutil.cpu_percent(interval=None)
                app_cpu = min(100.0, proc.cpu_percent(interval=None) / cores)
                rolling = monitor.rolling_cpu if monitor else sys_cpu
                ram_mb = proc.memory_info().rss / 1e6
                lat = inference_worker.last_latency_ms
                n_det = len(result.detections) if result else 0
                result_age_str = ""
                if result is not None:
                    age_s = (time.monotonic_ns() - result.published_monotonic_ns) / 1e9
                    result_age_str = f"  Age: {age_s:.1f}s"

                thr_str = ""
                if scheduler is not None:
                    thr_str = f"  Throttles: {scheduler.throttle_events}"

                paused_str = ""
                if sched_state == SchedulerState.OVERLOAD_PAUSED:
                    paused_str = "  [INFERENCE PAUSED]"

                verdict_str = ""
                quality_str = ""
                q_rej = inference_worker.stats.get("total_quality_rejected", 0)
                if enable_quality and result is not None:
                    if result.verdict is not None:
                        verdict_str = f"  Verdict: {result.verdict.value}"
                    if result.quality_result is not None:
                        qr = result.quality_result
                        flags_str = (",".join(qr.flags)) if qr.flags else "OK"
                        quality_str = (
                            f"  Brt:{qr.brightness:.0f} Blr:{qr.blur_score:.0f} "
                            f"Glr:{qr.glare_fraction:.3f} [{flags_str}]"
                        )
                    if q_rej > 0:
                        verdict_str += f"  QRej:{q_rej}"

                print(
                    f"[LIVE] Cam: {capture.state.value}  "
                    f"Ctrl: {sched_state_str}{paused_str}  "
                    f"Target: {target_fps:.1f} FPS  "
                    f"Act: {inf_f:.1f} FPS  Cap: {cap_f:.1f} FPS  "
                    f"SysCPU: {sys_cpu:.0f}%  RollCPU: {rolling:.0f}%  "
                    f"AppCPU: {app_cpu:.1f}%  RAM: {ram_mb:.0f}MB  "
                    f"Lat: {lat:.0f}ms  Det: {n_det}"
                    f"{result_age_str}{thr_str}{verdict_str}{quality_str}"
                )

                if duration is not None:
                    sample = {
                        "t": round(now - start_mono, 1),
                        "cap_fps": round(cap_f, 1),
                        "inf_fps": round(inf_f, 1),
                        "target_fps": round(target_fps, 1),
                        "sys_cpu_pct": round(sys_cpu, 1),
                        "rolling_cpu_pct": round(rolling, 1),
                        "app_cpu_pct": round(app_cpu, 1),
                        "ram_mb": round(ram_mb, 0),
                        "latency_ms": round(lat, 1),
                        "n_detections": n_det,
                        "sched_state": sched_state_str,
                    }
                    if enable_quality and result is not None:
                        sample["verdict"] = (
                            result.verdict.value if result.verdict else None
                        )
                        sample["quality_ms"] = round(result.quality_ms, 2)
                        sample["temporal_ms"] = round(result.temporal_ms, 2)
                        sample["inference_executed"] = result.inference_executed
                    bm_samples.append(sample)

                last_print = now

            if headless:
                time.sleep(0.05)
                continue

            # --- Preview rate throttle ---
            sched_state = scheduler.state if scheduler else None
            if sched_state in (SchedulerState.THROTTLED, SchedulerState.OVERLOAD_PAUSED):
                display_fps = min_preview_fps
            else:
                display_fps = normal_preview_fps
            display_interval = 1.0 / display_fps
            if now - last_display_time < display_interval:
                cv2.waitKey(1)
                continue
            last_display_time = now

            # --- Build display frame ---
            display = None
            is_paused = (sched_state == SchedulerState.OVERLOAD_PAUSED)
            if view_raw:
                if frame is not None:
                    display = frame.image_bgr.copy()
            else:
                if result is not None and not is_paused:
                    age_s = (time.monotonic_ns() - result.published_monotonic_ns) / 1e9
                    if age_s <= _STALE_RESULT_SECONDS:
                        display = result.annotated_bgr.copy()
                if display is None and frame is not None:
                    display = frame.image_bgr.copy()

            if display is None:
                display = np.zeros((480, 640, 3), dtype=np.uint8)

            cam_state = capture.state
            state_color = _COLOR_OK if cam_state == CameraState.STREAMING else _COLOR_ERR
            cap_f = capture_fps_tracker.fps()
            inf_f = inference_worker.inference_fps
            lat = inference_worker.last_latency_ms
            n_det = len(result.detections) if result else 0
            target_fps = inference_worker.get_target_fps()
            sched_str = sched_state.value if sched_state else "FIXED"

            if is_paused:
                freshness_text = "INFERENCE PAUSED (CPU overload)"
                fresh_color = _COLOR_ERR
            elif result is not None:
                age_s = (time.monotonic_ns() - result.published_monotonic_ns) / 1e9
                freshness_text = f"Result age: {age_s:.1f}s"
                fresh_color = _COLOR_OK if age_s <= 1.0 else _COLOR_WARN
            else:
                freshness_text = "Waiting for result…"
                fresh_color = _COLOR_WARN

            view_label = "RAW" if view_raw else "DETECT"
            lines = [
                (f"Cam: {cam_state.value}  Ctrl: {sched_str}  [{view_label}]",
                 state_color),
                (f"Target: {target_fps:.1f} FPS   Act: {inf_f:.1f} FPS   Cap: {cap_f:.1f} FPS",
                 _COLOR_OK),
                (f"Lat: {lat:.0f}ms   Det: {n_det}   R=raw D=detect S=save Q=exit",
                 _COLOR_OK),
                (freshness_text, fresh_color),
            ]

            # Phase 4: verdict + quality lines
            if enable_quality:
                if result is not None and result.verdict is not None:
                    v = result.verdict.value
                    vcol = _verdict_color(v)
                    reason = result.verdict_reason
                    lines.append((f"Verdict: {v}  {reason[:40]}", vcol))

                    if result.quality_result is not None:
                        qr = result.quality_result
                        flags_str = ",".join(qr.flags) if qr.flags else "OK"
                        q_ms = round(result.quality_ms, 1)
                        t_ms = round(result.temporal_ms, 1)
                        frm = "[F]" if qr.framing_confirmed else "[no framing — press F]"
                        lines.append((
                            f"Brt:{qr.brightness:.0f} Blr:{qr.blur_score:.0f} "
                            f"Glr:{qr.glare_fraction:.3f}  {flags_str}  "
                            f"Qms:{q_ms} Tms:{t_ms}  {frm}",
                            _COLOR_WARN if qr.flags else _COLOR_OK,
                        ))
                lines.append(("F=confirm-framing  N=new-pcb/reset", _COLOR_WARN))

            # Phase 5: session status overlay
            if session_mgr is not None:
                cur_sess = session_mgr.get_current_session()
                if cur_sess is not None:
                    state_col = _COLOR_OK if cur_sess.state.value == "INSPECTING" else _COLOR_WARN
                    ev_pending = writer.queue_depth if writer else 0
                    ev_saved = writer.saved_count if writer else 0
                    lines.append((
                        f"Session [{cur_sess.state.value}] board={cur_sess.board_label} "
                        f"ev_saved={ev_saved} pending={ev_pending}",
                        state_col,
                    ))
                else:
                    lines.append(("No session  B=begin  ", _COLOR_WARN))
                # Evidence-saved flash message
                if now < evidence_saved_until:
                    lines.append((evidence_saved_msg, _COLOR_OK))

            display = _draw_overlay(display, lines)

            h, w = display.shape[:2]
            if w > 1280 or h > 720:
                scale = min(1280 / w, 720 / h)
                display = cv2.resize(
                    display, (int(w * scale), int(h * scale)),
                    interpolation=cv2.INTER_AREA
                )

            cv2.imshow("Circuit Sentinal V2 — Live Inspection", display)

            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), ord("Q"), 27):
                break
            elif key in (ord("r"), ord("R")):
                view_raw = True
            elif key in (ord("d"), ord("D")):
                view_raw = False
            elif key in (ord("s"), ord("S")):
                if session_mgr is not None and evidence_mgr is not None:
                    cur_sess = session_mgr.get_current_session()
                    save_res = evidence_mgr.try_manual_save(result, cur_sess, zone_id)
                    if save_res.success:
                        evidence_saved_msg = "EVIDENCE QUEUED"
                        evidence_saved_until = time.monotonic() + 3.0
                        print(f"Evidence queued: {save_res.evidence_id}")
                    else:
                        print(f"Evidence save failed: {save_res.message}")
                else:
                    _save_snapshot(result, frame)
            elif key in (ord("b"), ord("B")):
                if session_mgr is not None:
                    try:
                        sess = session_mgr.start_session(board_label, zone_id)
                        evidence_mgr.reset_session(sess.session_id) if evidence_mgr else None
                        print(f"Session started: {sess.session_id}  board={sess.board_label}")
                    except RuntimeError as e:
                        print(f"[B] {e}")
            elif key in (ord("p"), ord("P")):
                if session_mgr is not None:
                    cur_sess = session_mgr.get_current_session()
                    if cur_sess is None:
                        print("[P] No active session")
                    elif cur_sess.state.value == "PAUSED":
                        session_mgr.resume_session()
                        print("Session resumed.")
                    else:
                        session_mgr.pause_session()
                        print("Session paused.")
            elif key in (ord("e"), ord("E")):
                if session_mgr is not None:
                    try:
                        rec = session_mgr.finish_session("pending")
                        if rec:
                            print(f"Session finalized: {rec.session_id}")
                    except RuntimeError as e:
                        print(f"[E] {e}")
            elif key in (ord("f"), ord("F")) and enable_quality:
                inference_worker.confirm_framing()
                print("Framing confirmed by operator (F key).")
            elif key in (ord("n"), ord("N")) and enable_quality:
                inference_worker.reset_temporal("new_pcb_operator")
                print("Temporal history reset — new PCB (N key).")

    except KeyboardInterrupt:
        pass
    finally:
        bg_stop.set()
        print("\nShutting down…")
        if session_mgr is not None:
            cur = session_mgr.get_current_session()
            if cur is not None and cur.state.value in ("INSPECTING", "PAUSED"):
                session_mgr.finish_session("pending")
        if scheduler is not None:
            scheduler.stop(timeout=3.0)
        inference_worker.stop(timeout=3.0)
        capture.stop(timeout=3.0)
        if writer is not None:
            writer.stop(timeout=5.0)
        if not headless:
            cv2.destroyAllWindows()

        stats = inference_worker.stats
        elapsed = time.monotonic() - start_mono
        thr_events = scheduler.throttle_events if scheduler else 0
        time_paused = scheduler.time_paused_seconds if scheduler else 0.0
        q_rej = stats.get("total_quality_rejected", 0)
        print(
            f"Session complete — {elapsed:.1f}s  "
            f"inferred={stats['total_inferred']}  skipped={stats['total_skipped']}  "
            f"quality_rejected={q_rej}  "
            f"mean_latency={stats['last_latency_ms']} ms  "
            f"throttles={thr_events}  paused={time_paused:.1f}s"
        )

        if duration is not None and bm_samples:
            _save_benchmark(
                bm_samples, args, elapsed, stats,
                thr_events, time_paused, mode, enable_quality,
            )


def _save_benchmark(
    samples: list[dict], args, elapsed: float, stats: dict,
    throttle_events: int, time_paused_seconds: float, mode: str,
    enable_quality: bool = False,
) -> None:
    if not samples:
        return
    cap_fpss = [s["cap_fps"] for s in samples]
    inf_fpss = [s["inf_fps"] for s in samples]
    sys_cpus = [s["sys_cpu_pct"] for s in samples]
    roll_cpus = [s["rolling_cpu_pct"] for s in samples]
    app_cpus = [s["app_cpu_pct"] for s in samples]
    lats = [s["latency_ms"] for s in samples if s["latency_ms"] > 0]
    over_50 = sum(1 for s in sys_cpus if s > 50)

    q_mss = [s.get("quality_ms", 0) for s in samples]
    t_mss = [s.get("temporal_ms", 0) for s in samples]
    n_inference_executed = sum(1 for s in samples if s.get("inference_executed", True))
    n_quality_rejected = stats.get("total_quality_rejected", 0)

    def _mean(xs): return round(sum(xs) / len(xs), 1) if xs else 0.0
    def _p95(xs):
        if not xs: return 0.0
        return round(sorted(xs)[int(len(xs) * 0.95)], 1)
    def _peak(xs): return round(max(xs), 1) if xs else 0.0

    report = {
        "source": str(args.source),
        "mode": mode,
        "runtime": args.runtime,
        "input_size": args.input_size,
        "initial_fps": args.fps,
        "max_fps": args.max_fps,
        "quality_gate_enabled": enable_quality and not getattr(args, "disable_quality_gate", False),
        "quality_gate_overridden": getattr(args, "disable_quality_gate", False),
        "confirm_framing_at_start": getattr(args, "confirm_framing", False),
        "bg_load_threads": getattr(args, "bg_load", 0),
        "duration_seconds": round(elapsed, 1),
        "headless": args.headless,
        "measured": {
            "capture_fps_mean": _mean(cap_fpss),
            "inference_fps_mean": _mean(inf_fpss),
            "sys_cpu_mean_pct": _mean(sys_cpus),
            "sys_cpu_p95_pct": _p95(sys_cpus),
            "rolling_cpu_mean_pct": _mean(roll_cpus),
            "app_cpu_mean_pct": _mean(app_cpus),
            "peak_app_ram_mb": _peak([s["ram_mb"] for s in samples]),
            "inference_latency_mean_ms": _mean(lats),
            "inference_latency_p95_ms": _p95(lats),
            "pct_samples_over_50_cpu": round(100 * over_50 / len(sys_cpus), 1) if sys_cpus else 0,
            "total_inferred": stats["total_inferred"],
            "total_skipped": stats["total_skipped"],
            "total_quality_rejected": n_quality_rejected,
            "frames_inference_executed": n_inference_executed,
            "throttle_events": throttle_events,
            "time_paused_seconds": round(time_paused_seconds, 1),
            "quality_ms_mean": _mean(q_mss),
            "temporal_ms_mean": _mean(t_mss),
        },
        "samples": samples,
    }

    # Phase 4 runs → reliability benchmark; Phase 3 runs → scheduler benchmark
    if enable_quality:
        out_path = Path("results") / "reliability_mvp_benchmark.json"
    else:
        out_path = Path("results") / "adaptive_scheduler_benchmark.json"
    out_path.parent.mkdir(exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2))
    print(f"Benchmark saved: {out_path}")
    m = report["measured"]
    print(
        f"  InfFPS: {m['inference_fps_mean']}  "
        f"SysCPU: {m['sys_cpu_mean_pct']}%  "
        f"Lat: {m['inference_latency_mean_ms']}ms  "
        f"QRej: {m['total_quality_rejected']}  "
        f"Throttles: {m['throttle_events']}  "
        f"Paused: {m['time_paused_seconds']}s"
    )


def main() -> None:
    settings = load_settings()

    p = argparse.ArgumentParser(
        description="Circuit Sentinal V2 — Live PCB Defect Detection",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--source", default=settings.camera_url or "0",
                   help="Camera source: IP URL, webcam index (0), or video file")
    p.add_argument("--fps", type=float, default=3.0,
                   help="Initial inference rate (FPS)")
    p.add_argument("--mode", choices=["fixed", "adaptive"], default="fixed",
                   help="fixed: constant FPS; adaptive: auto-regulates with CPU load")
    p.add_argument("--max-fps", type=float, default=5.0, dest="max_fps",
                   help="Maximum inference FPS ceiling (adaptive mode)")
    p.add_argument("--min-fps", type=float, default=settings.min_detection_fps,
                   dest="min_fps", help="Minimum inference FPS floor")
    p.add_argument("--conf", type=float, default=settings.candidate_conf)
    p.add_argument("--reporting-conf", type=float,
                   default=settings.reporting_conf, dest="reporting_conf",
                   help="Confidence threshold for DEFECT_FOUND verdict")
    p.add_argument("--model", default=str(settings.model_path))
    p.add_argument("--runtime", default=settings.model_runtime,
                   choices=["openvino", "pytorch"])
    p.add_argument("--input-size", type=int, default=settings.model_input_size,
                   dest="input_size")
    p.add_argument("--threads", type=int, default=settings.inference_threads)
    p.add_argument("--camera-width", type=int, default=settings.camera_width,
                   dest="camera_width")
    p.add_argument("--camera-height", type=int, default=settings.camera_height,
                   dest="camera_height")
    p.add_argument("--camera-fps", type=int, default=settings.camera_fps,
                   dest="camera_fps")
    p.add_argument("--headless", action="store_true")
    p.add_argument("--duration", type=float, default=None,
                   help="Run for N seconds then exit and save benchmark")
    p.add_argument("--bg-load", type=int, default=0, dest="bg_load",
                   help="Spawn N CPU-bound threads as background load (benchmark test D)")
    # Phase 5 session / persistence flags
    p.add_argument("--board-label", default="", dest="board_label",
                   help="Board label for new inspection sessions (e.g. PCB-REV3)")
    p.add_argument("--zone", default="ZONE-A",
                   help="Inspection zone identifier")
    p.add_argument("--no-persistence", action="store_false", dest="persistence",
                   help="Disable SQLite persistence for this run")
    # Phase 4 quality gate flags
    p.add_argument("--enable-quality", action="store_true", dest="enable_quality",
                   help="Enable Phase 4 ROI + optical quality gate + temporal tracker")
    p.add_argument("--disable-quality-gate", action="store_true", dest="disable_quality_gate",
                   help="With --enable-quality: assess quality but don't block inference")
    p.add_argument("--confirm-framing", action="store_true", dest="confirm_framing",
                   help="Confirm PCB framing at startup (useful for headless benchmarks)")
    # Scheduler tuning (rarely need to change)
    p.add_argument("--cpu-target", type=float, default=settings.cpu_target_pct,
                   dest="cpu_target")
    p.add_argument("--cpu-pressure", type=float, default=settings.cpu_pressure_pct,
                   dest="cpu_pressure")
    p.add_argument("--cpu-recovery", type=float, default=settings.cpu_recovery_pct,
                   dest="cpu_recovery")
    p.add_argument("--cooldown", type=float, default=settings.scheduler_cooldown_seconds)
    p.add_argument("--rolling-window", type=int, default=settings.cpu_rolling_window,
                   dest="rolling_window")
    p.add_argument("--sample-interval", type=float, default=settings.cpu_sample_interval,
                   dest="sample_interval")
    p.add_argument("--downshift-samples", type=int, default=settings.cpu_downshift_samples,
                   dest="downshift_samples")
    p.add_argument("--overload-samples", type=int, default=settings.cpu_overload_samples,
                   dest="overload_samples")
    p.add_argument("--recovery-samples", type=int, default=settings.cpu_recovery_samples,
                   dest="recovery_samples")

    args = p.parse_args()
    if args.duration is not None:
        args.headless = True

    run(args)


if __name__ == "__main__":
    main()
