"""SQLite persistence layer for Circuit Sentinal V2.

One writer connection owned by BackgroundWriter thread.
Read connections opened per-query and closed immediately.
Schema version managed via PRAGMA user_version.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Optional

_SCHEMA_VERSION = 1
_BUSY_TIMEOUT_MS = 5000


def _connect(db_path: Path, write: bool = False) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=_BUSY_TIMEOUT_MS / 1000.0,
                           check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute(f"PRAGMA busy_timeout={_BUSY_TIMEOUT_MS}")
    if write:
        conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def _ensure_schema(conn: sqlite3.Connection) -> None:
    cur = conn.execute("PRAGMA user_version")
    version = cur.fetchone()[0]
    if version >= _SCHEMA_VERSION:
        return
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS sessions (
        id              TEXT PRIMARY KEY,
        board_label     TEXT NOT NULL,
        zone_id         TEXT NOT NULL DEFAULT 'ZONE-A',
        started_at      TEXT NOT NULL,
        finished_at     TEXT,
        status          TEXT NOT NULL DEFAULT 'INSPECTING',
        operator_disposition TEXT NOT NULL DEFAULT 'pending',
        model_sha256    TEXT,
        profile_json    TEXT,
        notes           TEXT
    );

    CREATE TABLE IF NOT EXISTS evidence (
        id              TEXT PRIMARY KEY,
        session_id      TEXT NOT NULL REFERENCES sessions(id),
        source_generation TEXT NOT NULL,
        frame_id        INTEGER NOT NULL,
        zone_id         TEXT NOT NULL DEFAULT 'ZONE-A',
        captured_at     TEXT NOT NULL,
        verdict         TEXT NOT NULL,
        quality_json    TEXT,
        timing_json     TEXT,
        image_path      TEXT,
        reason_codes_json TEXT,
        UNIQUE(session_id, source_generation, frame_id)
    );

    CREATE TABLE IF NOT EXISTS detections (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        evidence_id     TEXT NOT NULL REFERENCES evidence(id),
        class_id        INTEGER NOT NULL,
        class_name      TEXT NOT NULL,
        x1              REAL NOT NULL,
        y1              REAL NOT NULL,
        x2              REAL NOT NULL,
        y2              REAL NOT NULL,
        confidence_raw  REAL NOT NULL,
        confidence_calibrated REAL,
        confirmed       INTEGER NOT NULL DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS reviews (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        evidence_id     TEXT NOT NULL REFERENCES evidence(id),
        reviewed_at     TEXT NOT NULL,
        disposition     TEXT NOT NULL,
        notes           TEXT
    );

    CREATE TABLE IF NOT EXISTS telemetry (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id      TEXT NOT NULL REFERENCES sessions(id),
        sampled_at      TEXT NOT NULL,
        app_cpu_pct     REAL,
        system_cpu_pct  REAL,
        rss_mb          REAL,
        preview_fps     REAL,
        inference_fps   REAL,
        p95_latency_ms  REAL,
        controller_state TEXT
    );

    CREATE INDEX IF NOT EXISTS idx_sessions_started_at ON sessions(started_at);
    CREATE INDEX IF NOT EXISTS idx_evidence_session_id ON evidence(session_id);
    CREATE INDEX IF NOT EXISTS idx_telemetry_session_id ON telemetry(session_id);
    """)
    conn.execute(f"PRAGMA user_version={_SCHEMA_VERSION}")
    conn.commit()


# ---------------------------------------------------------------------------
# Session CRUD
# ---------------------------------------------------------------------------

def insert_session(conn: sqlite3.Connection, session_id: str, board_label: str,
                   zone_id: str, started_at: str, model_sha256: Optional[str],
                   profile_json: Optional[str]) -> None:
    conn.execute(
        "INSERT INTO sessions (id,board_label,zone_id,started_at,status,"
        "model_sha256,profile_json) VALUES (?,?,?,?,?,?,?)",
        (session_id, board_label, zone_id, started_at, "INSPECTING",
         model_sha256, profile_json),
    )
    conn.commit()


def update_session_status(conn: sqlite3.Connection, session_id: str, status: str,
                          finished_at: Optional[str] = None) -> None:
    if finished_at:
        conn.execute(
            "UPDATE sessions SET status=?, finished_at=? WHERE id=?",
            (status, finished_at, session_id),
        )
    else:
        conn.execute("UPDATE sessions SET status=? WHERE id=?", (status, session_id))
    conn.commit()


def update_session_disposition(conn: sqlite3.Connection, session_id: str,
                                disposition: str, notes: Optional[str] = None) -> None:
    conn.execute(
        "UPDATE sessions SET operator_disposition=?, notes=? WHERE id=?",
        (disposition, notes, session_id),
    )
    conn.commit()


def get_session_row(db_path: Path, session_id: str) -> Optional[dict]:
    with _connect(db_path) as conn:
        row = conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
    return dict(row) if row else None


def list_session_rows(db_path: Path, limit: int = 20, offset: int = 0,
                      status: Optional[str] = None,
                      board_label: Optional[str] = None) -> list[dict]:
    clauses = []
    params: list[Any] = []
    if status:
        clauses.append("status=?"); params.append(status)
    if board_label:
        clauses.append("board_label=?"); params.append(board_label)
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    params += [limit, offset]
    with _connect(db_path) as conn:
        rows = conn.execute(
            f"SELECT * FROM sessions {where} ORDER BY started_at DESC LIMIT ? OFFSET ?",
            params,
        ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Evidence CRUD
# ---------------------------------------------------------------------------

def insert_evidence(conn: sqlite3.Connection, ev_id: str, session_id: str,
                    source_generation: str, frame_id: int, zone_id: str,
                    captured_at: str, verdict: str, quality_json: Optional[str],
                    timing_json: Optional[str], image_path: Optional[str],
                    reason_codes_json: Optional[str]) -> None:
    conn.execute(
        "INSERT OR IGNORE INTO evidence "
        "(id,session_id,source_generation,frame_id,zone_id,captured_at,verdict,"
        "quality_json,timing_json,image_path,reason_codes_json) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (ev_id, session_id, source_generation, frame_id, zone_id, captured_at,
         verdict, quality_json, timing_json, image_path, reason_codes_json),
    )


def insert_detection(conn: sqlite3.Connection, evidence_id: str, class_id: int,
                     class_name: str, x1: float, y1: float, x2: float, y2: float,
                     confidence_raw: float, confidence_calibrated: Optional[float],
                     confirmed: bool) -> None:
    conn.execute(
        "INSERT INTO detections "
        "(evidence_id,class_id,class_name,x1,y1,x2,y2,confidence_raw,"
        "confidence_calibrated,confirmed) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (evidence_id, class_id, class_name, x1, y1, x2, y2, confidence_raw,
         confidence_calibrated, int(confirmed)),
    )


def get_evidence_row(db_path: Path, evidence_id: str) -> Optional[dict]:
    with _connect(db_path) as conn:
        row = conn.execute("SELECT * FROM evidence WHERE id=?", (evidence_id,)).fetchone()
    return dict(row) if row else None


def list_evidence_rows(db_path: Path, session_id: str, limit: int = 50,
                       offset: int = 0,
                       verdict: Optional[str] = None) -> list[dict]:
    clauses = ["session_id=?"]
    params: list[Any] = [session_id]
    if verdict:
        clauses.append("verdict=?"); params.append(verdict)
    params += [limit, offset]
    with _connect(db_path) as conn:
        rows = conn.execute(
            f"SELECT * FROM evidence WHERE {' AND '.join(clauses)} "
            "ORDER BY captured_at DESC LIMIT ? OFFSET ?",
            params,
        ).fetchall()
    return [dict(r) for r in rows]


def get_session_summary(db_path: Path, session_id: str) -> Optional[dict]:
    sess = get_session_row(db_path, session_id)
    if not sess:
        return None
    with _connect(db_path) as conn:
        ev_count = conn.execute(
            "SELECT COUNT(*) FROM evidence WHERE session_id=?", (session_id,)
        ).fetchone()[0]
        det_count = conn.execute(
            "SELECT COUNT(*) FROM detections d JOIN evidence e ON d.evidence_id=e.id "
            "WHERE e.session_id=?", (session_id,)
        ).fetchone()[0]
        verdict_rows = conn.execute(
            "SELECT verdict, COUNT(*) AS cnt FROM evidence WHERE session_id=? "
            "GROUP BY verdict", (session_id,)
        ).fetchall()
    verdict_counts = {r["verdict"]: r["cnt"] for r in verdict_rows}
    return {
        **sess,
        "evidence_count": ev_count,
        "detection_count": det_count,
        "verdict_counts": verdict_counts,
    }


# ---------------------------------------------------------------------------
# Reviews CRUD
# ---------------------------------------------------------------------------

def insert_review(conn: sqlite3.Connection, evidence_id: str, reviewed_at: str,
                  disposition: str, notes: Optional[str] = None) -> None:
    conn.execute(
        "INSERT INTO reviews (evidence_id,reviewed_at,disposition,notes) VALUES (?,?,?,?)",
        (evidence_id, reviewed_at, disposition, notes),
    )
    conn.commit()


def add_review(db_path: Path, evidence_id: str, disposition: str,
               notes: Optional[str] = None) -> None:
    reviewed_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with _connect(db_path, write=True) as conn:
        insert_review(conn, evidence_id, reviewed_at, disposition, notes)


def get_reviews(db_path: Path, evidence_id: str) -> list[dict]:
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM reviews WHERE evidence_id=? ORDER BY reviewed_at",
            (evidence_id,),
        ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Telemetry
# ---------------------------------------------------------------------------

def insert_telemetry(conn: sqlite3.Connection, session_id: str, sampled_at: str,
                     app_cpu_pct: float, system_cpu_pct: float, rss_mb: float,
                     inference_fps: float, p95_latency_ms: float,
                     controller_state: str) -> None:
    conn.execute(
        "INSERT INTO telemetry (session_id,sampled_at,app_cpu_pct,system_cpu_pct,"
        "rss_mb,inference_fps,p95_latency_ms,controller_state) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (session_id, sampled_at, app_cpu_pct, system_cpu_pct, rss_mb,
         inference_fps, p95_latency_ms, controller_state),
    )


# ---------------------------------------------------------------------------
# Database initialization
# ---------------------------------------------------------------------------

def init_db(db_path: Path) -> sqlite3.Connection:
    """Create / open the write connection and ensure schema exists."""
    conn = _connect(db_path, write=True)
    _ensure_schema(conn)
    return conn


def recover_interrupted_sessions(db_path: Path) -> int:
    """Mark any INSPECTING/PAUSED sessions from prior runs as INTERRUPTED."""
    with _connect(db_path, write=True) as conn:
        result = conn.execute(
            "UPDATE sessions SET status='INTERRUPTED', finished_at=? "
            "WHERE status IN ('INSPECTING','PAUSED') AND finished_at IS NULL",
            (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),),
        )
        conn.commit()
        return result.rowcount
