"""Tests for app/database.py — SQLite persistence layer."""
import sqlite3
import time
import uuid
from pathlib import Path

import pytest

from app import database as db


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def tmp_db(tmp_path):
    """Return a fresh DB path; schema is applied by init_db."""
    return tmp_path / "test.db"


@pytest.fixture
def write_conn(tmp_db):
    """Open a write connection with schema; close after test."""
    conn = db.init_db(tmp_db)
    yield conn, tmp_db
    conn.close()


# ---------------------------------------------------------------------------
# Schema and initialization
# ---------------------------------------------------------------------------

class TestInit:
    def test_init_creates_file(self, tmp_db):
        conn = db.init_db(tmp_db)
        conn.close()
        assert tmp_db.exists()

    def test_init_idempotent(self, tmp_db):
        conn1 = db.init_db(tmp_db)
        conn1.close()
        conn2 = db.init_db(tmp_db)
        conn2.close()
        assert tmp_db.exists()

    def test_wal_mode_enabled(self, tmp_db):
        conn = db.init_db(tmp_db)
        row = conn.execute("PRAGMA journal_mode").fetchone()
        assert row[0].lower() == "wal"
        conn.close()

    def test_foreign_keys_on(self, tmp_db):
        conn = db.init_db(tmp_db)
        row = conn.execute("PRAGMA foreign_keys").fetchone()
        assert row[0] == 1
        conn.close()

    def test_schema_version_set(self, tmp_db):
        conn = db.init_db(tmp_db)
        row = conn.execute("PRAGMA user_version").fetchone()
        assert row[0] >= 1
        conn.close()

    def test_tables_exist(self, tmp_db):
        conn = db.init_db(tmp_db)
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()}
        conn.close()
        assert {"sessions", "evidence", "detections", "reviews", "telemetry"}.issubset(tables)

    def test_recover_interrupted_no_sessions(self, tmp_db):
        db.init_db(tmp_db).close()
        n = db.recover_interrupted_sessions(tmp_db)
        assert n == 0

    def test_recover_interrupted_marks_active_sessions(self, tmp_db):
        conn = db.init_db(tmp_db)
        sid = str(uuid.uuid4())
        db.insert_session(conn, sid, "PCB-1", "ZONE-A",
                          "2026-01-01T00:00:00Z", None, None)
        conn.close()
        n = db.recover_interrupted_sessions(tmp_db)
        assert n == 1
        row = db.get_session_row(tmp_db, sid)
        assert row["status"] == "INTERRUPTED"


# ---------------------------------------------------------------------------
# Session CRUD
# ---------------------------------------------------------------------------

class TestSessionCRUD:
    def _make_session(self, conn, board="BOARD-1", zone="ZONE-A"):
        sid = str(uuid.uuid4())
        started = "2026-01-01T12:00:00Z"
        db.insert_session(conn, sid, board, zone, started, None, None)
        return sid, started

    def test_insert_and_get(self, write_conn):
        conn, db_path = write_conn
        sid, started = self._make_session(conn)
        row = db.get_session_row(db_path, sid)
        assert row is not None
        assert row["id"] == sid
        assert row["board_label"] == "BOARD-1"
        assert row["status"] == "INSPECTING"

    def test_get_nonexistent_returns_none(self, write_conn):
        _, db_path = write_conn
        assert db.get_session_row(db_path, "nosuchid") is None

    def test_update_status(self, write_conn):
        conn, db_path = write_conn
        sid, _ = self._make_session(conn)
        db.update_session_status(conn, sid, "PAUSED")
        row = db.get_session_row(db_path, sid)
        assert row["status"] == "PAUSED"

    def test_update_status_with_finished_at(self, write_conn):
        conn, db_path = write_conn
        sid, _ = self._make_session(conn)
        fin = "2026-01-01T12:05:00Z"
        db.update_session_status(conn, sid, "FINALIZED", fin)
        row = db.get_session_row(db_path, sid)
        assert row["status"] == "FINALIZED"
        assert row["finished_at"] == fin

    def test_update_disposition(self, write_conn):
        conn, db_path = write_conn
        sid, _ = self._make_session(conn)
        db.update_session_disposition(conn, sid, "confirmed_defect", "looks bad")
        row = db.get_session_row(db_path, sid)
        assert row["operator_disposition"] == "confirmed_defect"
        assert row["notes"] == "looks bad"

    def test_list_sessions_all(self, write_conn):
        conn, db_path = write_conn
        for i in range(3):
            self._make_session(conn, board=f"PCB-{i}")
        rows = db.list_session_rows(db_path, limit=10)
        assert len(rows) == 3

    def test_list_sessions_filter_status(self, write_conn):
        conn, db_path = write_conn
        sid, _ = self._make_session(conn)
        db.update_session_status(conn, sid, "PAUSED")
        self._make_session(conn)
        rows = db.list_session_rows(db_path, status="PAUSED")
        assert len(rows) == 1

    def test_list_sessions_filter_board(self, write_conn):
        conn, db_path = write_conn
        self._make_session(conn, board="ALPHA")
        self._make_session(conn, board="BETA")
        rows = db.list_session_rows(db_path, board_label="ALPHA")
        assert len(rows) == 1
        assert rows[0]["board_label"] == "ALPHA"


# ---------------------------------------------------------------------------
# Evidence CRUD
# ---------------------------------------------------------------------------

class TestEvidenceCRUD:
    def _session(self, conn):
        sid = str(uuid.uuid4())
        db.insert_session(conn, sid, "BOARD", "ZONE-A", "2026-01-01T00:00:00Z", None, None)
        return sid

    def _evidence(self, conn, sid, frame_id=1):
        ev_id = str(uuid.uuid4())
        gen = "gen-001"
        db.insert_evidence(
            conn, ev_id, sid, gen, frame_id, "ZONE-A",
            "2026-01-01T00:00:01Z", "DEFECT_FOUND",
            '{"brightness":120}', '{"model_ms":40}', "evidence/x.jpg", "[]",
        )
        return ev_id

    def test_insert_and_get(self, write_conn):
        conn, db_path = write_conn
        sid = self._session(conn)
        ev_id = self._evidence(conn, sid)
        conn.commit()
        row = db.get_evidence_row(db_path, ev_id)
        assert row is not None
        assert row["verdict"] == "DEFECT_FOUND"

    def test_duplicate_session_generation_frame_ignored(self, write_conn):
        conn, db_path = write_conn
        sid = self._session(conn)
        ev1 = self._evidence(conn, sid, frame_id=5)
        # Second insert with same session+gen+frame_id should be silently ignored (INSERT OR IGNORE)
        ev2 = str(uuid.uuid4())
        db.insert_evidence(
            conn, ev2, sid, "gen-001", 5, "ZONE-A",
            "2026-01-01T00:00:02Z", "NO_DEFECT_OBSERVED",
            None, None, None, None,
        )
        conn.commit()
        rows = db.list_evidence_rows(db_path, sid)
        assert len(rows) == 1
        assert rows[0]["id"] == ev1

    def test_insert_detection(self, write_conn):
        conn, db_path = write_conn
        sid = self._session(conn)
        ev_id = self._evidence(conn, sid)
        db.insert_detection(conn, ev_id, 0, "open_circuit", 10, 20, 100, 200, 0.85, 0.80, True)
        conn.commit()
        summary = db.get_session_summary(db_path, sid)
        assert summary["detection_count"] == 1

    def test_list_evidence_filter_verdict(self, write_conn):
        conn, db_path = write_conn
        sid = self._session(conn)
        self._evidence(conn, sid, frame_id=1)  # DEFECT_FOUND
        ev2 = str(uuid.uuid4())
        db.insert_evidence(
            conn, ev2, sid, "gen-001", 2, "ZONE-A",
            "2026-01-01T00:00:02Z", "NO_DEFECT_OBSERVED",
            None, None, None, None,
        )
        conn.commit()
        rows = db.list_evidence_rows(db_path, sid, verdict="DEFECT_FOUND")
        assert len(rows) == 1
        assert rows[0]["verdict"] == "DEFECT_FOUND"

    def test_session_summary(self, write_conn):
        conn, db_path = write_conn
        sid = self._session(conn)
        self._evidence(conn, sid, frame_id=1)
        self._evidence(conn, sid, frame_id=2)
        conn.commit()
        s = db.get_session_summary(db_path, sid)
        assert s["evidence_count"] == 2
        assert "DEFECT_FOUND" in s["verdict_counts"]

    def test_summary_nonexistent_returns_none(self, write_conn):
        _, db_path = write_conn
        assert db.get_session_summary(db_path, "ghost") is None

    def test_foreign_key_enforcement(self, tmp_db):
        conn = db.init_db(tmp_db)
        ev_id = str(uuid.uuid4())
        with pytest.raises(Exception):
            db.insert_evidence(
                conn, ev_id, "nosuchsession", "gen", 1, "Z",
                "2026-01-01T00:00:00Z", "DEFECT_FOUND",
                None, None, None, None,
            )
            conn.commit()
        conn.close()


# ---------------------------------------------------------------------------
# Reviews
# ---------------------------------------------------------------------------

class TestReviews:
    def _setup(self, write_conn):
        conn, db_path = write_conn
        sid = str(uuid.uuid4())
        db.insert_session(conn, sid, "B", "Z", "2026-01-01T00:00:00Z", None, None)
        ev_id = str(uuid.uuid4())
        db.insert_evidence(conn, ev_id, sid, "gen", 1, "Z",
                           "2026-01-01T00:00:01Z", "DEFECT_FOUND",
                           None, None, None, None)
        conn.commit()
        return db_path, ev_id

    def test_add_and_get_review(self, write_conn):
        db_path, ev_id = self._setup(write_conn)
        db.add_review(db_path, ev_id, "confirmed_defect", "confirmed by operator")
        reviews = db.get_reviews(db_path, ev_id)
        assert len(reviews) == 1
        assert reviews[0]["disposition"] == "confirmed_defect"

    def test_multiple_reviews_ordered(self, write_conn):
        db_path, ev_id = self._setup(write_conn)
        db.add_review(db_path, ev_id, "operator_cleared", "first")
        db.add_review(db_path, ev_id, "confirmed_defect", "second")
        reviews = db.get_reviews(db_path, ev_id)
        assert len(reviews) == 2


# ---------------------------------------------------------------------------
# Persistence across reopen
# ---------------------------------------------------------------------------

class TestPersistence:
    def test_data_survives_reconnect(self, tmp_db):
        conn = db.init_db(tmp_db)
        sid = str(uuid.uuid4())
        db.insert_session(conn, sid, "PCB-X", "ZONE-A", "2026-01-01T00:00:00Z", None, None)
        conn.close()
        # Reopen via read connection
        row = db.get_session_row(tmp_db, sid)
        assert row is not None
        assert row["board_label"] == "PCB-X"
