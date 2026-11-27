"""Validated runtime configuration loaded from environment variables."""

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

_VALID_RUNTIMES = {"openvino", "pytorch"}
_VALID_INPUT_SIZES = {320, 416, 512, 640}


def _env_int(key: str, default: int) -> int:
    return int(os.environ.get(key, default))


def _env_float(key: str, default: float) -> float:
    return float(os.environ.get(key, default))


def _env_str(key: str, default: str) -> str:
    return os.environ.get(key, default)


class Settings:
    """Immutable runtime profile; construct once, share by reference."""

    def __init__(self) -> None:
        self.app_host: str = _env_str("APP_HOST", "127.0.0.1")
        self.app_port: int = _env_int("APP_PORT", 8000)

        self.camera_url: str = _env_str("CAMERA_URL", "")
        self.camera_width: int = _env_int("CAMERA_WIDTH", 1280)
        self.camera_height: int = _env_int("CAMERA_HEIGHT", 720)
        self.camera_fps: int = _env_int("CAMERA_FPS", 15)

        self.model_path: Path = Path(_env_str("MODEL_PATH", "models/best_openvino_model"))
        self.model_runtime: str = _env_str("MODEL_RUNTIME", "openvino").lower()
        self.model_input_size: int = _env_int("MODEL_INPUT_SIZE", 416)
        self.inference_threads: int = _env_int("INFERENCE_THREADS", 2)

        self.cpu_target_pct: float = _env_float("CPU_TARGET_PCT", 50.0)
        self.cpu_pressure_pct: float = _env_float("CPU_PRESSURE_PCT", 45.0)
        self.cpu_recovery_pct: float = _env_float("CPU_RECOVERY_PCT", 42.0)
        self.cpu_sample_interval: float = _env_float("CPU_SAMPLE_INTERVAL_SECONDS", 1.0)
        self.cpu_rolling_window: int = _env_int("CPU_ROLLING_WINDOW", 5)
        self.scheduler_cooldown_seconds: float = _env_float("SCHEDULER_COOLDOWN_SECONDS", 3.0)
        self.cpu_downshift_samples: int = _env_int("CPU_DOWNSHIFT_SAMPLES", 2)
        self.cpu_overload_samples: int = _env_int("CPU_OVERLOAD_SAMPLES", 3)
        self.cpu_recovery_samples: int = _env_int("CPU_RECOVERY_SAMPLES", 3)

        self.initial_detection_fps: float = _env_float("INITIAL_DETECTION_FPS", 6.0)
        self.min_detection_fps: float = _env_float("MIN_DETECTION_FPS", 3.0)
        self.max_detection_fps: float = _env_float("MAX_DETECTION_FPS", 8.0)
        self.preview_fps: float = _env_float("PREVIEW_FPS", 10.0)
        self.min_preview_fps: float = _env_float("MIN_PREVIEW_FPS", 5.0)

        self.stale_frame_seconds: float = _env_float("STALE_FRAME_SECONDS", 2.0)
        self.stale_result_seconds: float = _env_float("STALE_RESULT_SECONDS", 1.0)
        self.candidate_conf: float = _env_float("CANDIDATE_CONF", 0.05)
        self.reporting_conf: float = _env_float("REPORTING_CONF", 0.30)

        # Phase 4 — ROI
        self.roi_x1: float = _env_float("ROI_X1", 0.15)
        self.roi_y1: float = _env_float("ROI_Y1", 0.15)
        self.roi_x2: float = _env_float("ROI_X2", 0.85)
        self.roi_y2: float = _env_float("ROI_Y2", 0.85)

        # Phase 4 — Quality gate
        self.quality_gate_enabled: bool = os.environ.get("QUALITY_GATE_ENABLED", "true").lower() not in ("false", "0", "no")
        self.quality_thumbnail_size: int = _env_int("QUALITY_THUMBNAIL_SIZE", 320)
        self.brightness_min: float = _env_float("BRIGHTNESS_MIN", 40.0)
        self.brightness_max: float = _env_float("BRIGHTNESS_MAX", 215.0)
        self.blur_threshold: float = _env_float("BLUR_THRESHOLD", 40.0)
        self.glare_pixel_threshold: int = _env_int("GLARE_PIXEL_THRESHOLD", 250)
        self.glare_fraction_max: float = _env_float("GLARE_FRACTION_MAX", 0.08)

        # Phase 4 — Temporal consistency
        self.temporal_window: int = _env_int("TEMPORAL_WINDOW", 3)
        self.temporal_confirmation_count: int = _env_int("TEMPORAL_CONFIRMATION_COUNT", 2)
        self.temporal_iou_threshold: float = _env_float("TEMPORAL_IOU_THRESHOLD", 0.30)
        self.temporal_max_age_seconds: float = _env_float("TEMPORAL_MAX_AGE_SECONDS", 1.5)
        self.scene_change_threshold: float = _env_float("SCENE_CHANGE_THRESHOLD", 20.0)

        self.db_path: Path = Path(_env_str("DB_PATH", "storage/inspections.db"))
        self.evidence_dir: Path = Path(_env_str("EVIDENCE_DIR", "storage/evidence"))

        # Phase 5 — Persistence
        self.persistence_enabled: bool = os.environ.get("PERSISTENCE_ENABLED", "true").lower() not in ("false", "0", "no")
        self.auto_save_evidence: bool = os.environ.get("AUTO_SAVE_EVIDENCE", "true").lower() not in ("false", "0", "no")
        self.evidence_cooldown_seconds: float = _env_float("EVIDENCE_COOLDOWN_SECONDS", 10.0)
        self.writer_queue_size: int = _env_int("WRITER_QUEUE_SIZE", 16)
        self.jpeg_quality: int = _env_int("JPEG_QUALITY", 85)
        self.telemetry_persistence_enabled: bool = os.environ.get("TELEMETRY_PERSISTENCE_ENABLED", "false").lower() not in ("false", "0", "no")
        self.telemetry_save_interval_seconds: float = _env_float("TELEMETRY_SAVE_INTERVAL_SECONDS", 10.0)
        self.evidence_storage_limit_mb: float = _env_float("EVIDENCE_STORAGE_LIMIT_MB", 2048.0)

        # Phase 6 — API server
        self.cors_allow_origin: str = _env_str("CORS_ALLOW_ORIGIN", "http://localhost:5173")
        self.stream_jpeg_quality: int = _env_int("STREAM_JPEG_QUALITY", 70)
        self.ws_broadcast_interval: float = _env_float("WS_BROADCAST_INTERVAL_SECONDS", 0.2)
        self.auto_save_loop_interval: float = _env_float("AUTO_SAVE_LOOP_INTERVAL_SECONDS", 0.2)
        self.preview_encode_interval: float = _env_float("PREVIEW_ENCODE_INTERVAL_SECONDS", 0.1)

        self._validate()

    def _validate(self) -> None:
        if self.model_runtime not in _VALID_RUNTIMES:
            raise ValueError(
                f"MODEL_RUNTIME must be one of {_VALID_RUNTIMES}, got '{self.model_runtime}'"
            )
        if self.model_input_size not in _VALID_INPUT_SIZES:
            raise ValueError(
                f"MODEL_INPUT_SIZE must be one of {_VALID_INPUT_SIZES}, got {self.model_input_size}"
            )
        if not (0.0 < self.candidate_conf < 1.0):
            raise ValueError(
                f"CANDIDATE_CONF must be in (0, 1), got {self.candidate_conf}"
            )
        if not (0.0 < self.reporting_conf < 1.0):
            raise ValueError(
                f"REPORTING_CONF must be in (0, 1), got {self.reporting_conf}"
            )
        if self.candidate_conf >= self.reporting_conf:
            raise ValueError(
                f"CANDIDATE_CONF ({self.candidate_conf}) must be < REPORTING_CONF ({self.reporting_conf})"
            )
        if not (0.0 <= self.roi_x1 < self.roi_x2 <= 1.0):
            raise ValueError(
                f"ROI_X1/X2 must satisfy 0 <= x1 < x2 <= 1, got {self.roi_x1}/{self.roi_x2}"
            )
        if not (0.0 <= self.roi_y1 < self.roi_y2 <= 1.0):
            raise ValueError(
                f"ROI_Y1/Y2 must satisfy 0 <= y1 < y2 <= 1, got {self.roi_y1}/{self.roi_y2}"
            )
        if self.brightness_min < 0 or self.brightness_min >= self.brightness_max:
            raise ValueError(
                f"BRIGHTNESS_MIN/MAX invalid: {self.brightness_min}/{self.brightness_max}"
            )
        if self.blur_threshold <= 0:
            raise ValueError(f"BLUR_THRESHOLD must be > 0, got {self.blur_threshold}")
        if not (0.0 < self.glare_fraction_max < 1.0):
            raise ValueError(f"GLARE_FRACTION_MAX must be in (0, 1), got {self.glare_fraction_max}")
        if self.temporal_window < 2:
            raise ValueError(f"TEMPORAL_WINDOW must be >= 2, got {self.temporal_window}")
        if not (1 <= self.temporal_confirmation_count <= self.temporal_window):
            raise ValueError(
                f"TEMPORAL_CONFIRMATION_COUNT ({self.temporal_confirmation_count}) "
                f"must be in [1, TEMPORAL_WINDOW={self.temporal_window}]"
            )
        if not (0.0 < self.temporal_iou_threshold < 1.0):
            raise ValueError(
                f"TEMPORAL_IOU_THRESHOLD must be in (0, 1), got {self.temporal_iou_threshold}"
            )
        if self.temporal_max_age_seconds <= 0:
            raise ValueError(
                f"TEMPORAL_MAX_AGE_SECONDS must be > 0, got {self.temporal_max_age_seconds}"
            )
        if not (1 <= self.inference_threads <= 16):
            raise ValueError(
                f"INFERENCE_THREADS must be 1–16, got {self.inference_threads}"
            )
        if self.min_detection_fps <= 0:
            raise ValueError("MIN_DETECTION_FPS must be positive")
        if self.max_detection_fps < self.min_detection_fps:
            raise ValueError(
                f"MAX_DETECTION_FPS ({self.max_detection_fps}) must be >= MIN_DETECTION_FPS ({self.min_detection_fps})"
            )
        if not (self.min_detection_fps <= self.initial_detection_fps <= self.max_detection_fps):
            raise ValueError(
                f"INITIAL_DETECTION_FPS ({self.initial_detection_fps}) must be in "
                f"[{self.min_detection_fps}, {self.max_detection_fps}]"
            )
        if not (0 < self.cpu_target_pct <= 100):
            raise ValueError(f"CPU_TARGET_PCT must be in (0, 100], got {self.cpu_target_pct}")
        if not (0 < self.cpu_pressure_pct < self.cpu_target_pct):
            raise ValueError(
                f"CPU_PRESSURE_PCT must be in (0, CPU_TARGET_PCT), got {self.cpu_pressure_pct}"
            )
        if not (0 < self.cpu_recovery_pct < self.cpu_pressure_pct):
            raise ValueError(
                f"CPU_RECOVERY_PCT must be < CPU_PRESSURE_PCT, got {self.cpu_recovery_pct}"
            )
        if self.cpu_rolling_window < 1:
            raise ValueError(f"CPU_ROLLING_WINDOW must be >= 1, got {self.cpu_rolling_window}")
        if self.scheduler_cooldown_seconds < 0:
            raise ValueError("SCHEDULER_COOLDOWN_SECONDS must be >= 0")
        if self.min_preview_fps <= 0 or self.min_preview_fps > self.preview_fps:
            raise ValueError(
                f"MIN_PREVIEW_FPS must be in (0, PREVIEW_FPS], got {self.min_preview_fps}"
            )
        if not (1 <= self.writer_queue_size <= 256):
            raise ValueError(f"WRITER_QUEUE_SIZE must be 1–256, got {self.writer_queue_size}")
        if not (50 <= self.jpeg_quality <= 100):
            raise ValueError(f"JPEG_QUALITY must be 50–100, got {self.jpeg_quality}")
        if self.evidence_cooldown_seconds < 0:
            raise ValueError("EVIDENCE_COOLDOWN_SECONDS must be >= 0")
        if self.telemetry_save_interval_seconds <= 0:
            raise ValueError("TELEMETRY_SAVE_INTERVAL_SECONDS must be > 0")
        if self.evidence_storage_limit_mb <= 0:
            raise ValueError("EVIDENCE_STORAGE_LIMIT_MB must be > 0")
        if not (50 <= self.stream_jpeg_quality <= 100):
            raise ValueError(f"STREAM_JPEG_QUALITY must be 50–100, got {self.stream_jpeg_quality}")
        if self.ws_broadcast_interval <= 0:
            raise ValueError("WS_BROADCAST_INTERVAL_SECONDS must be > 0")
        if self.auto_save_loop_interval <= 0:
            raise ValueError("AUTO_SAVE_LOOP_INTERVAL_SECONDS must be > 0")
        if self.preview_encode_interval <= 0:
            raise ValueError("PREVIEW_ENCODE_INTERVAL_SECONDS must be > 0")


def load_settings() -> Settings:
    return Settings()
