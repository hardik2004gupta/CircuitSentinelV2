"""Tests for app/config.py — configuration validation."""

import os
import pytest
from unittest.mock import patch


def _make_settings(**overrides):
    from app.config import Settings
    env = {
        "MODEL_RUNTIME": "openvino",
        "MODEL_INPUT_SIZE": "416",
        "INFERENCE_THREADS": "2",
        "CANDIDATE_CONF": "0.05",
        "CPU_TARGET_PCT": "50",
        "INITIAL_DETECTION_FPS": "6",
        "MIN_DETECTION_FPS": "3",
        "MAX_DETECTION_FPS": "8",
    }
    env.update({k: str(v) for k, v in overrides.items()})
    with patch.dict(os.environ, env, clear=False):
        return Settings()


def test_default_settings_valid():
    s = _make_settings()
    assert s.model_runtime == "openvino"
    assert s.model_input_size == 416
    assert s.inference_threads == 2
    assert s.candidate_conf == pytest.approx(0.05)
    assert s.min_detection_fps <= s.initial_detection_fps <= s.max_detection_fps


def test_pytorch_runtime_valid():
    s = _make_settings(MODEL_RUNTIME="pytorch")
    assert s.model_runtime == "pytorch"


def test_invalid_runtime_raises():
    with pytest.raises(ValueError, match="MODEL_RUNTIME"):
        _make_settings(MODEL_RUNTIME="cuda")


def test_invalid_input_size_raises():
    with pytest.raises(ValueError, match="MODEL_INPUT_SIZE"):
        _make_settings(MODEL_INPUT_SIZE="800")


def test_valid_input_sizes():
    for size in [320, 416, 640]:
        s = _make_settings(MODEL_INPUT_SIZE=str(size))
        assert s.model_input_size == size


def test_invalid_confidence_zero_raises():
    with pytest.raises(ValueError, match="CANDIDATE_CONF"):
        _make_settings(CANDIDATE_CONF="0.0")


def test_invalid_confidence_one_raises():
    with pytest.raises(ValueError, match="CANDIDATE_CONF"):
        _make_settings(CANDIDATE_CONF="1.0")


def test_invalid_thread_count_zero():
    with pytest.raises(ValueError, match="INFERENCE_THREADS"):
        _make_settings(INFERENCE_THREADS="0")


def test_invalid_thread_count_too_high():
    with pytest.raises(ValueError, match="INFERENCE_THREADS"):
        _make_settings(INFERENCE_THREADS="17")


def test_inconsistent_fps_max_less_than_min():
    with pytest.raises(ValueError):
        _make_settings(MIN_DETECTION_FPS="8", MAX_DETECTION_FPS="3", INITIAL_DETECTION_FPS="6")


def test_initial_fps_outside_bounds():
    with pytest.raises(ValueError):
        _make_settings(MIN_DETECTION_FPS="3", MAX_DETECTION_FPS="8", INITIAL_DETECTION_FPS="10")


def test_cpu_target_valid():
    # cpu_pressure_pct must be < cpu_target_pct, so use a high enough target
    s = _make_settings(CPU_TARGET_PCT="60")
    assert s.cpu_target_pct == pytest.approx(60.0)


def test_cpu_target_invalid_zero():
    with pytest.raises(ValueError, match="CPU_TARGET_PCT"):
        _make_settings(CPU_TARGET_PCT="0")
