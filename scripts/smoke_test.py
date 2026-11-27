"""Basic smoke test for Circuit Sentinal V2 backend.

Usage:
    python scripts/smoke_test.py                  # basic API tests (no camera)
    python scripts/smoke_test.py --host 127.0.0.1 --port 8000
"""
from __future__ import annotations

import argparse
import sys
import urllib.request
import urllib.error
import json
import time

_PASS = "\033[32mPASS\033[0m"
_FAIL = "\033[31mFAIL\033[0m"
_SKIP = "\033[33mSKIP\033[0m"


def _get(base: str, path: str, timeout: int = 5):
    url = base + path
    req = urllib.request.Request(url)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, json.loads(r.read())


def run(host: str, port: int) -> bool:
    base = f"http://{host}:{port}/api/v1"
    results: list[tuple[str, str, str]] = []
    all_pass = True

    def check(label: str, fn):
        nonlocal all_pass
        try:
            fn()
            results.append((label, _PASS, ""))
        except Exception as exc:
            results.append((label, _FAIL, str(exc)[:120]))
            all_pass = False

    # 1. Backend connectivity
    def _health():
        status, body = _get(base, "/health")
        assert status == 200
        assert body.get("model_ok") is True, f"model_ok={body.get('model_ok')}"
        assert body.get("db_ok") is True, f"db_ok={body.get('db_ok')}"
    check("Backend connectivity + model ready", _health)

    # 2. Live status
    def _live():
        status, body = _get(base, "/status/live")
        assert status == 200
        assert "verdict" in body
    check("Live status endpoint", _live)

    # 3. Telemetry
    def _telemetry():
        status, body = _get(base, "/status/telemetry")
        assert status == 200
        assert "sys_cpu_pct" in body
        assert "rss_mb" in body
    check("Telemetry endpoint", _telemetry)

    # 4. Camera state (expect NOT_CONNECTED)
    def _camera():
        status, body = _get(base, "/status/live")
        assert status == 200
        cam = body.get("camera_state")
        assert cam is not None, "camera_state missing"
        # Accept any valid state
    check("Camera state available", _camera)

    # 5. Session history
    def _sessions():
        status, body = _get(base, "/sessions?limit=5")
        assert status == 200
        assert isinstance(body, list)
    check("Session history endpoint", _sessions)

    # 6. Research runs
    def _research():
        status, body = _get(base, "/research/runs")
        assert status == 200
        assert "runs" in body
        assert isinstance(body["runs"], list)
    check("Research runs endpoint", _research)

    # 7. System storage
    def _storage():
        status, body = _get(base, "/system/storage")
        assert status == 200
        assert "db_size_bytes" in body
    check("System storage endpoint", _storage)

    # 8. Frontend index (served from web/dist when available)
    def _frontend():
        url = f"http://{host}:{port}/"
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=5) as r:
            content = r.read().decode("utf-8", errors="replace")
        assert "Circuit Sentinal" in content or "<div id=\"root\">" in content, \
            "index.html not served or unexpected content"
    check("Production frontend served at /", _frontend)

    # Print results
    print()
    print(f"  Circuit Sentinal V2 — Smoke Test  ({host}:{port})")
    print(f"  {'─' * 50}")
    for label, outcome, detail in results:
        line = f"  {outcome}  {label}"
        if detail:
            line += f"\n       {detail}"
        print(line)
    print(f"  {'─' * 50}")
    verdict = _PASS if all_pass else _FAIL
    print(f"  Overall: {verdict}")
    print()
    return all_pass


def main():
    p = argparse.ArgumentParser(description="Circuit Sentinal V2 smoke test")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    args = p.parse_args()

    # Wait briefly for server if it just started
    base_url = f"http://{args.host}:{args.port}/api/v1/health"
    for _ in range(5):
        try:
            urllib.request.urlopen(base_url, timeout=2)
            break
        except Exception:
            time.sleep(1)

    ok = run(args.host, args.port)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
