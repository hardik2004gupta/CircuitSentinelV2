"""CLI history viewer for Circuit Sentinal V2 inspection sessions.

Usage:
  # List recent sessions
  python -m scripts.inspect_history

  # Show detail for one session
  python -m scripts.inspect_history --session SESSION_ID

  # Show last 5 sessions
  python -m scripts.inspect_history --limit 5
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from app import database as db
from app.config import load_settings


def _fmt_duration(started_at: str, finished_at: str | None) -> str:
    if not finished_at:
        return "ongoing"
    try:
        from datetime import datetime, timezone
        fmt = "%Y-%m-%dT%H:%M:%SZ"
        s = datetime.strptime(started_at, fmt).replace(tzinfo=timezone.utc)
        e = datetime.strptime(finished_at, fmt).replace(tzinfo=timezone.utc)
        sec = int((e - s).total_seconds())
        if sec < 60:
            return f"{sec}s"
        return f"{sec // 60}m {sec % 60}s"
    except Exception:
        return "?"


def _list_sessions(db_path: Path, limit: int, status: str | None,
                   board: str | None) -> None:
    rows = db.list_session_rows(db_path, limit=limit, status=status,
                                board_label=board)
    if not rows:
        print("No sessions found.")
        return

    print(f"{'ID[:8]':<10} {'Board':<20} {'Zone':<10} {'Started':<21} {'Status':<14} {'Disp':<18} {'Duration':<10}")
    print("-" * 105)
    for r in rows:
        sid = r["id"][:8]
        board_l = (r["board_label"] or "")[:19]
        zone = (r["zone_id"] or "")[:9]
        started = r["started_at"][:19].replace("T", " ")
        status_v = r["status"][:13]
        disp = (r["operator_disposition"] or "")[:17]
        dur = _fmt_duration(r["started_at"], r.get("finished_at"))
        print(f"{sid:<10} {board_l:<20} {zone:<10} {started:<21} {status_v:<14} {disp:<18} {dur:<10}")

    print(f"\n{len(rows)} session(s) shown (limit={limit})")


def _show_session(db_path: Path, session_id: str) -> None:
    summary = db.get_session_summary(db_path, session_id)
    if summary is None:
        # Try partial match
        rows = db.list_session_rows(db_path, limit=200)
        matches = [r for r in rows if r["id"].startswith(session_id)]
        if len(matches) == 1:
            summary = db.get_session_summary(db_path, matches[0]["id"])
        elif len(matches) > 1:
            print(f"Ambiguous prefix '{session_id}' — matches:")
            for m in matches:
                print(f"  {m['id']}")
            return
        else:
            print(f"Session not found: {session_id}")
            return

    print("=" * 60)
    print(f"Session:     {summary['id']}")
    print(f"Board:       {summary['board_label']}")
    print(f"Zone:        {summary['zone_id']}")
    print(f"Started:     {summary['started_at']}")
    print(f"Finished:    {summary.get('finished_at') or '(not finalized)'}")
    print(f"Status:      {summary['status']}")
    print(f"Disposition: {summary['operator_disposition']}")
    if summary.get("model_sha256"):
        print(f"Model SHA:   {summary['model_sha256'][:16]}…")
    if summary.get("notes"):
        print(f"Notes:       {summary['notes']}")
    print()
    print(f"Evidence records:  {summary['evidence_count']}")
    print(f"Detection records: {summary['detection_count']}")
    print(f"Duration:          {_fmt_duration(summary['started_at'], summary.get('finished_at'))}")

    vc = summary.get("verdict_counts", {})
    if vc:
        print("\nVerdict breakdown:")
        for v, cnt in sorted(vc.items()):
            print(f"  {v:<30} {cnt}")

    # List evidence rows
    ev_rows = db.list_evidence_rows(db_path, summary["id"], limit=20)
    if ev_rows:
        print(f"\nEvidence (last {len(ev_rows)}):")
        print(f"  {'Evidence ID[:8]':<18} {'Captured':<21} {'Verdict':<24} {'Frame':<8}")
        print("  " + "-" * 72)
        for ev in ev_rows:
            eid = ev["id"][:8]
            cap = ev["captured_at"][:19].replace("T", " ")
            verd = ev["verdict"][:23]
            fid = ev.get("frame_id", "?")
            print(f"  {eid:<18} {cap:<21} {verd:<24} {fid:<8}")


def main() -> None:
    settings = load_settings()
    p = argparse.ArgumentParser(
        description="Circuit Sentinal V2 — Inspection history viewer",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--session", default=None,
                   help="Session ID (or prefix) to show in detail")
    p.add_argument("--limit", type=int, default=20,
                   help="Max sessions to list")
    p.add_argument("--status", default=None,
                   help="Filter by status (INSPECTING, PAUSED, FINALIZED, INTERRUPTED)")
    p.add_argument("--board", default=None,
                   help="Filter by board label")
    p.add_argument("--db", default=str(settings.db_path),
                   help="Path to SQLite database")
    args = p.parse_args()

    db_path = Path(args.db)
    if not db_path.exists():
        print(f"Database not found: {db_path}")
        sys.exit(0)

    if args.session:
        _show_session(db_path, args.session)
    else:
        _list_sessions(db_path, args.limit, args.status, args.board)


if __name__ == "__main__":
    main()
