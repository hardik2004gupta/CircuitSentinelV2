"""Tests for app.reliability: _iou, TemporalTracker, compute_verdict."""
import time
import numpy as np
import pytest

from app.reliability import _iou, TemporalTracker, compute_verdict
from app.schemas import Detection, InspectionVerdict, QualityResult


def _det(x1, y1, x2, y2, cls=0, conf=0.5, confirmed=False, support=0):
    return Detection(
        class_id=cls, class_name="open_circuit",
        x1=x1, y1=y1, x2=x2, y2=y2,
        confidence_raw=conf,
        confirmed=confirmed, temporal_support=support,
    )


def _ok_quality(framing=True):
    return QualityResult(
        brightness=100.0, blur_score=100.0, glare_fraction=0.01,
        framing_confirmed=framing, is_acceptable=True,
        flags=[], guidance=[],
    )


def _bad_quality(flags=None):
    return QualityResult(
        brightness=10.0, blur_score=5.0, glare_fraction=0.0,
        framing_confirmed=False, is_acceptable=False,
        flags=flags or ["TOO_DARK", "BLURRY", "FRAMING_UNCONFIRMED"], guidance=[],
    )


def _roi_image(val=128):
    return np.full((64, 64, 3), val, dtype=np.uint8)


# ---- _iou ----

class TestIoU:
    def test_identical_boxes_iou_one(self):
        d = _det(0, 0, 10, 10)
        assert _iou(d, d) == pytest.approx(1.0)

    def test_no_overlap_iou_zero(self):
        a = _det(0, 0, 10, 10)
        b = _det(20, 20, 30, 30)
        assert _iou(a, b) == pytest.approx(0.0)

    def test_half_overlap(self):
        a = _det(0, 0, 10, 10)
        b = _det(5, 0, 15, 10)
        # intersection = 5×10 = 50, union = 100+100-50 = 150
        assert _iou(a, b) == pytest.approx(50 / 150)

    def test_zero_area_box_returns_zero(self):
        a = _det(5, 5, 5, 10)  # zero width
        b = _det(0, 0, 10, 10)
        assert _iou(a, b) == pytest.approx(0.0)

    def test_symmetry(self):
        a = _det(0, 0, 10, 10)
        b = _det(5, 5, 15, 15)
        assert _iou(a, b) == pytest.approx(_iou(b, a))


# ---- TemporalTracker ----

class TestTemporalTracker:
    def _tracker(self, window=3, confirm_n=2, iou=0.3):
        return TemporalTracker(window=window, confirm_n=confirm_n,
                               iou_threshold=iou, max_age_seconds=10.0,
                               scene_change_threshold=20.0)

    def test_first_frame_no_confirmation(self):
        t = self._tracker()
        dets = [_det(0, 0, 10, 10, conf=0.8)]
        result = t.update(dets, _roi_image(), "gen1")
        assert not result[0].confirmed
        assert result[0].temporal_support == 0

    def test_two_matching_frames_confirms(self):
        t = self._tracker(window=3, confirm_n=2)
        d = _det(0, 0, 10, 10, conf=0.8)
        t.update([d], _roi_image(), "gen1", timestamp=0.0)
        result = t.update([d], _roi_image(), "gen1", timestamp=0.5)
        assert result[0].confirmed
        assert result[0].temporal_support >= 1

    def test_one_match_not_confirmed_with_confirm_n_2(self):
        t = self._tracker(window=3, confirm_n=2)
        d = _det(0, 0, 10, 10, conf=0.8)
        # Only one frame → cannot confirm (needs at least 1 prior + current)
        result = t.update([d], _roi_image(), "gen1", timestamp=0.0)
        assert not result[0].confirmed

    def test_low_iou_does_not_confirm(self):
        t = self._tracker(iou=0.5)
        d1 = _det(0, 0, 10, 10, conf=0.8)
        d2 = _det(8, 8, 18, 18, conf=0.8)  # very low overlap with d1
        t.update([d1], _roi_image(), "gen1", timestamp=0.0)
        result = t.update([d2], _roi_image(), "gen1", timestamp=0.5)
        assert not result[0].confirmed

    def test_different_class_does_not_confirm(self):
        t = self._tracker()
        d1 = _det(0, 0, 10, 10, cls=0, conf=0.8)
        d2 = _det(0, 0, 10, 10, cls=1, conf=0.8)
        t.update([d1], _roi_image(), "gen1", timestamp=0.0)
        result = t.update([d2], _roi_image(), "gen1", timestamp=0.5)
        assert not result[0].confirmed

    def test_expired_entries_dont_count(self):
        t = TemporalTracker(window=3, confirm_n=2, iou_threshold=0.3,
                            max_age_seconds=0.1, scene_change_threshold=20.0)
        d = _det(0, 0, 10, 10, conf=0.8)
        t.update([d], _roi_image(), "gen1", timestamp=0.0)
        # 1 second later — entry expired
        result = t.update([d], _roi_image(), "gen1", timestamp=1.0)
        assert not result[0].confirmed

    def test_window_bounded(self):
        t = self._tracker(window=3)
        for i in range(10):
            t.update([_det(0, 0, 10, 10, conf=0.8)], _roi_image(), "gen1",
                     timestamp=float(i) * 0.1)
        assert len(t._history) <= 3

    def test_reset_clears_history(self):
        t = self._tracker()
        t.update([_det(0, 0, 10, 10)], _roi_image(), "gen1", timestamp=0.0)
        t.update([_det(0, 0, 10, 10)], _roi_image(), "gen1", timestamp=0.3)
        t.reset("test")
        assert t.valid_obs_count == 0
        assert len(t._history) == 0

    def test_scene_change_clears_history(self):
        t = TemporalTracker(window=3, confirm_n=2, iou_threshold=0.3,
                            max_age_seconds=10.0, scene_change_threshold=5.0)
        d = _det(0, 0, 10, 10, conf=0.8)
        t.update([d], np.full((64, 64, 3), 100, dtype=np.uint8), "gen1", timestamp=0.0)
        # Very different thumbnail → scene change
        result = t.update([d], np.full((64, 64, 3), 200, dtype=np.uint8), "gen1",
                          timestamp=0.3)
        assert not result[0].confirmed

    def test_wrong_generation_entries_expired(self):
        t = self._tracker()
        d = _det(0, 0, 10, 10, conf=0.8)
        t.update([d], _roi_image(), "gen1", timestamp=0.0)
        # New generation — old entry discarded
        result = t.update([d], _roi_image(), "gen2", timestamp=0.3)
        assert not result[0].confirmed

    def test_valid_obs_count_increments(self):
        t = self._tracker()
        for i in range(3):
            t.update([], _roi_image(), "gen1", timestamp=float(i) * 0.3)
        assert t.valid_obs_count == 3

    def test_valid_obs_reset_on_reset(self):
        t = self._tracker()
        t.update([], _roi_image(), "gen1", timestamp=0.0)
        t.reset()
        assert t.valid_obs_count == 0


# ---- compute_verdict ----

class TestComputeVerdict:
    def test_unavailable_no_camera(self):
        v, r = compute_verdict(
            camera_available=False, scheduler_paused=False,
            quality_result=_ok_quality(), detections=[],
            quality_gate_enabled=True, quality_gate_overridden=False,
            framing_confirmed=True, valid_obs_count=5, reporting_conf=0.30,
        )
        assert v == InspectionVerdict.UNAVAILABLE

    def test_unavailable_scheduler_paused(self):
        v, r = compute_verdict(
            camera_available=True, scheduler_paused=True,
            quality_result=_ok_quality(), detections=[],
            quality_gate_enabled=True, quality_gate_overridden=False,
            framing_confirmed=True, valid_obs_count=5, reporting_conf=0.30,
        )
        assert v == InspectionVerdict.UNAVAILABLE

    def test_unavailable_no_quality_result(self):
        v, r = compute_verdict(
            camera_available=True, scheduler_paused=False,
            quality_result=None, detections=[],
            quality_gate_enabled=True, quality_gate_overridden=False,
            framing_confirmed=True, valid_obs_count=5, reporting_conf=0.30,
        )
        assert v == InspectionVerdict.UNAVAILABLE

    def test_recapture_when_quality_bad(self):
        v, r = compute_verdict(
            camera_available=True, scheduler_paused=False,
            quality_result=_bad_quality(), detections=[],
            quality_gate_enabled=True, quality_gate_overridden=False,
            framing_confirmed=False, valid_obs_count=0, reporting_conf=0.30,
        )
        assert v == InspectionVerdict.RECAPTURE_REQUIRED

    def test_recapture_suppressed_when_gate_disabled(self):
        v, r = compute_verdict(
            camera_available=True, scheduler_paused=False,
            quality_result=_bad_quality(), detections=[],
            quality_gate_enabled=False, quality_gate_overridden=False,
            framing_confirmed=True, valid_obs_count=5, reporting_conf=0.30,
        )
        # Gate disabled → should NOT return RECAPTURE_REQUIRED
        assert v != InspectionVerdict.RECAPTURE_REQUIRED

    def test_defect_found_confirmed_above_threshold(self):
        d = _det(0, 0, 10, 10, conf=0.75, confirmed=True)
        v, r = compute_verdict(
            camera_available=True, scheduler_paused=False,
            quality_result=_ok_quality(), detections=[d],
            quality_gate_enabled=True, quality_gate_overridden=False,
            framing_confirmed=True, valid_obs_count=3, reporting_conf=0.30,
        )
        assert v == InspectionVerdict.DEFECT_FOUND

    def test_review_required_unconfirmed_above_threshold(self):
        d = _det(0, 0, 10, 10, conf=0.75, confirmed=False)
        v, r = compute_verdict(
            camera_available=True, scheduler_paused=False,
            quality_result=_ok_quality(), detections=[d],
            quality_gate_enabled=True, quality_gate_overridden=False,
            framing_confirmed=True, valid_obs_count=3, reporting_conf=0.30,
        )
        assert v == InspectionVerdict.REVIEW_REQUIRED

    def test_review_required_gate_overridden_bad_quality(self):
        v, r = compute_verdict(
            camera_available=True, scheduler_paused=False,
            quality_result=_bad_quality(), detections=[],
            quality_gate_enabled=True, quality_gate_overridden=True,
            framing_confirmed=False, valid_obs_count=0, reporting_conf=0.30,
        )
        assert v == InspectionVerdict.REVIEW_REQUIRED

    def test_no_defect_observed(self):
        v, r = compute_verdict(
            camera_available=True, scheduler_paused=False,
            quality_result=_ok_quality(framing=True), detections=[],
            quality_gate_enabled=True, quality_gate_overridden=False,
            framing_confirmed=True, valid_obs_count=5, reporting_conf=0.30,
        )
        assert v == InspectionVerdict.NO_DEFECT_OBSERVED

    def test_review_required_accumulating_obs(self):
        v, r = compute_verdict(
            camera_available=True, scheduler_paused=False,
            quality_result=_ok_quality(), detections=[],
            quality_gate_enabled=True, quality_gate_overridden=False,
            framing_confirmed=True, valid_obs_count=1, reporting_conf=0.30,
        )
        # Only 1 observation — not enough for NO_DEFECT_OBSERVED
        assert v == InspectionVerdict.REVIEW_REQUIRED

    def test_review_required_framing_unconfirmed(self):
        v, r = compute_verdict(
            camera_available=True, scheduler_paused=False,
            quality_result=_ok_quality(framing=False), detections=[],
            quality_gate_enabled=True, quality_gate_overridden=False,
            framing_confirmed=False, valid_obs_count=5, reporting_conf=0.30,
        )
        assert v == InspectionVerdict.REVIEW_REQUIRED

    def test_below_reporting_conf_does_not_trigger_defect(self):
        d = _det(0, 0, 10, 10, conf=0.1, confirmed=True)
        v, r = compute_verdict(
            camera_available=True, scheduler_paused=False,
            quality_result=_ok_quality(), detections=[d],
            quality_gate_enabled=True, quality_gate_overridden=False,
            framing_confirmed=True, valid_obs_count=5, reporting_conf=0.30,
        )
        # Below 0.30 → not DEFECT_FOUND (no candidates above threshold)
        assert v == InspectionVerdict.NO_DEFECT_OBSERVED

    def test_verdict_reason_non_empty_on_defect(self):
        d = _det(0, 0, 10, 10, conf=0.75, confirmed=True)
        v, r = compute_verdict(
            camera_available=True, scheduler_paused=False,
            quality_result=_ok_quality(), detections=[d],
            quality_gate_enabled=True, quality_gate_overridden=False,
            framing_confirmed=True, valid_obs_count=3, reporting_conf=0.30,
        )
        assert v == InspectionVerdict.DEFECT_FOUND
        assert len(r) > 0
