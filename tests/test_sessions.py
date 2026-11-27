"""Tests for InspectionSessionManager in app/inspection.py."""
import threading
import time
import uuid

import pytest

from app.inspection import InspectionSessionManager
from app.schemas import SessionState, VALID_DISPOSITIONS


# ---------------------------------------------------------------------------
# Minimal stub writer — records calls, no DB access
# ---------------------------------------------------------------------------

class StubWriter:
    def __init__(self):
        self.calls = []
        self._lock = threading.Lock()

    def write_session(self, session_id, board_label, zone_id, started_at,
                      model_sha256, profile_json):
        with self._lock:
            self.calls.append(("write_session", session_id, board_label))

    def update_session(self, session_id, status, finished_at=None):
        with self._lock:
            self.calls.append(("update_session", session_id, status))

    def update_disposition(self, session_id, disposition, notes=None):
        with self._lock:
            self.calls.append(("update_disposition", session_id, disposition))


class StubInferenceWorker:
    def __init__(self):
        self.reset_calls = []

    def reset_temporal(self, reason: str):
        self.reset_calls.append(reason)


@pytest.fixture
def writer():
    return StubWriter()


@pytest.fixture
def iworker():
    return StubInferenceWorker()


@pytest.fixture
def mgr(writer, iworker):
    return InspectionSessionManager(
        writer=writer,
        inference_worker=iworker,
        model_sha256="abc123",
    )


# ---------------------------------------------------------------------------
# Start session
# ---------------------------------------------------------------------------

class TestStartSession:
    def test_start_creates_inspecting_session(self, mgr):
        sess = mgr.start_session("PCB-1", "ZONE-A")
        assert sess.state == SessionState.INSPECTING
        assert sess.board_label == "PCB-1"
        assert sess.zone_id == "ZONE-A"

    def test_start_autogenerates_board_label(self, mgr):
        sess = mgr.start_session()
        assert sess.board_label.startswith("PCB-")

    def test_start_persists_session_id(self, mgr):
        sess = mgr.start_session("PCB-X")
        assert len(sess.session_id) == 36  # UUID format

    def test_start_calls_writer(self, mgr, writer):
        sess = mgr.start_session("PCB-W")
        assert any(c[0] == "write_session" and c[2] == "PCB-W"
                   for c in writer.calls)

    def test_start_resets_temporal_history(self, mgr, iworker):
        mgr.start_session("PCB-T")
        assert "new_session" in iworker.reset_calls

    def test_start_twice_raises(self, mgr):
        mgr.start_session("PCB-1")
        with pytest.raises(RuntimeError, match="already active"):
            mgr.start_session("PCB-2")

    def test_get_current_session_returns_none_initially(self, mgr):
        assert mgr.get_current_session() is None

    def test_is_active_true_after_start(self, mgr):
        mgr.start_session()
        assert mgr.is_active is True

    def test_is_active_false_initially(self, mgr):
        assert mgr.is_active is False

    def test_model_sha_stored(self, mgr):
        sess = mgr.start_session()
        assert sess.model_sha256 == "abc123"


# ---------------------------------------------------------------------------
# Pause and resume
# ---------------------------------------------------------------------------

class TestPauseResume:
    def test_pause_transitions_to_paused(self, mgr):
        mgr.start_session()
        mgr.pause_session()
        sess = mgr.get_current_session()
        assert sess.state == SessionState.PAUSED

    def test_pause_sets_manual_pause_flag(self, mgr):
        mgr.start_session()
        mgr.pause_session()
        assert mgr.is_paused_by_operator is True

    def test_resume_transitions_to_inspecting(self, mgr):
        mgr.start_session()
        mgr.pause_session()
        mgr.resume_session()
        sess = mgr.get_current_session()
        assert sess.state == SessionState.INSPECTING

    def test_resume_clears_manual_pause_flag(self, mgr):
        mgr.start_session()
        mgr.pause_session()
        mgr.resume_session()
        assert mgr.is_paused_by_operator is False

    def test_pause_without_session_raises(self, mgr):
        with pytest.raises(RuntimeError):
            mgr.pause_session()

    def test_resume_without_paused_session_raises(self, mgr):
        mgr.start_session()
        with pytest.raises(RuntimeError):
            mgr.resume_session()

    def test_pause_calls_writer(self, mgr, writer):
        sess = mgr.start_session()
        mgr.pause_session()
        assert any(c[0] == "update_session" and c[2] == "PAUSED"
                   for c in writer.calls)

    def test_resume_calls_writer(self, mgr, writer):
        mgr.start_session()
        mgr.pause_session()
        mgr.resume_session()
        assert any(c[0] == "update_session" and c[2] == "INSPECTING"
                   for c in writer.calls)


# ---------------------------------------------------------------------------
# Finish session
# ---------------------------------------------------------------------------

class TestFinishSession:
    def test_finish_inspecting_session(self, mgr):
        mgr.start_session()
        rec = mgr.finish_session("confirmed_defect")
        assert rec.state == SessionState.FINALIZED
        assert rec.operator_disposition == "confirmed_defect"
        assert rec.finished_at is not None

    def test_finish_paused_session(self, mgr):
        mgr.start_session()
        mgr.pause_session()
        rec = mgr.finish_session("operator_cleared")
        assert rec.state == SessionState.FINALIZED

    def test_finish_clears_current_session(self, mgr):
        mgr.start_session()
        mgr.finish_session("pending")
        assert mgr.get_current_session() is None

    def test_finish_allows_new_session_after(self, mgr):
        mgr.start_session("PCB-A")
        mgr.finish_session("pending")
        sess2 = mgr.start_session("PCB-B")
        assert sess2.board_label == "PCB-B"

    def test_finish_invalid_disposition_raises(self, mgr):
        mgr.start_session()
        with pytest.raises(ValueError, match="Invalid disposition"):
            mgr.finish_session("garbage_value")

    def test_finish_no_session_returns_none(self, mgr):
        result = mgr.finish_session("pending")
        assert result is None

    def test_finish_calls_writer(self, mgr, writer):
        sess = mgr.start_session()
        mgr.finish_session("confirmed_defect")
        assert any(c[0] == "update_session" and c[2] == "FINALIZED"
                   for c in writer.calls)
        assert any(c[0] == "update_disposition" and c[2] == "confirmed_defect"
                   for c in writer.calls)

    def test_all_valid_dispositions_accepted(self, mgr, writer, iworker):
        for disp in VALID_DISPOSITIONS:
            m = InspectionSessionManager(writer=writer, inference_worker=iworker)
            m.start_session()
            rec = m.finish_session(disp)
            assert rec.operator_disposition == disp


# ---------------------------------------------------------------------------
# Manual pause not overridden by scheduler check
# ---------------------------------------------------------------------------

class TestManualPauseIndependence:
    def test_is_paused_by_operator_independent_of_state(self, mgr):
        """is_paused_by_operator tracks manual pauses, not scheduler state."""
        mgr.start_session()
        # Before any pause, flag is False
        assert mgr.is_paused_by_operator is False
        # Scheduler would call pause_session() on overload — manual_pause set True
        mgr.pause_session()
        assert mgr.is_paused_by_operator is True
        # Resume by operator — flag cleared
        mgr.resume_session()
        assert mgr.is_paused_by_operator is False


# ---------------------------------------------------------------------------
# No writer (None)
# ---------------------------------------------------------------------------

class TestNoWriter:
    def test_start_without_writer(self, iworker):
        m = InspectionSessionManager(writer=None, inference_worker=iworker)
        sess = m.start_session("PCB-1")
        assert sess.board_label == "PCB-1"

    def test_finish_without_writer(self, iworker):
        m = InspectionSessionManager(writer=None, inference_worker=iworker)
        m.start_session()
        rec = m.finish_session("pending")
        assert rec is not None
