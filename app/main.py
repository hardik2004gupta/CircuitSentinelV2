"""FastAPI application entry point for Circuit Sentinal V2.

Creates one FastAPI app, one Uvicorn worker, one runtime.
Camera and inference workers are NOT started at launch — idle until
the operator calls POST /api/v1/camera/connect.
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from app.config import load_settings
from app.runtime import AppRuntime, build_runtime, _encode_jpeg

_DIST = Path(__file__).resolve().parent.parent / "web" / "dist"

log = logging.getLogger("circuit_sentinel")

# ---------------------------------------------------------------------------
# Background async tasks
# ---------------------------------------------------------------------------

async def _preview_encode_loop(rt: AppRuntime) -> None:
    """Encode raw camera frames into JPEG at ~preview_fps for MJPEG subscribers."""
    interval = rt.settings.preview_encode_interval
    loop = asyncio.get_running_loop()
    while rt.running:
        await asyncio.sleep(interval)
        frame = rt.frame_mailbox.get_latest()
        if frame is None:
            continue
        try:
            jpeg = await loop.run_in_executor(
                None, _encode_jpeg, frame.image_bgr, rt.settings.stream_jpeg_quality
            )
            if jpeg is not None:
                rt.raw_cache.update(frame.frame_id, jpeg)
        except Exception:
            pass


async def _annotated_encode_loop(rt: AppRuntime) -> None:
    """Encode annotated result frames at ~preview_fps for MJPEG subscribers.

    Uses a local counter as the cache key so the MJPEG generator always sees a
    "new" frame every encode tick — even when inference has stalled and the same
    result.frame_id sits in result_mailbox indefinitely.  StreamCache's frame_id
    deduplication is intentionally bypassed here; the raw-stream loop still uses
    the camera frame_id for correct deduplication there.
    """
    interval = rt.settings.preview_encode_interval
    loop = asyncio.get_running_loop()
    _encode_seq: int = 0
    while rt.running:
        await asyncio.sleep(interval)
        result = rt.result_mailbox.get_latest() if rt.result_mailbox else None
        if result is not None:
            image_bgr = result.annotated_bgr
        else:
            # No inference result yet (quality gate blocking or inference not started).
            # Fall back to the raw frame so the annotated stream is never black.
            frame = rt.frame_mailbox.get_latest()
            if frame is None:
                continue
            image_bgr = frame.image_bgr
        try:
            jpeg = await loop.run_in_executor(
                None, _encode_jpeg, image_bgr, rt.settings.stream_jpeg_quality
            )
            if jpeg is not None:
                _encode_seq += 1
                rt.annotated_cache.update(_encode_seq, jpeg)
        except Exception:
            pass


async def _auto_save_loop(rt: AppRuntime) -> None:
    """Auto-save evidence at ~5 Hz when a session is active and policy allows."""
    interval = rt.settings.auto_save_loop_interval
    last_frame_id = -1
    while rt.running:
        await asyncio.sleep(interval)
        if rt.evidence_mgr is None or rt.session_mgr is None:
            continue
        result = rt.result_mailbox.get_latest() if rt.result_mailbox else None
        if result is None or result.frame_id == last_frame_id:
            continue
        last_frame_id = result.frame_id
        sess = rt.session_mgr.get_current_session()
        if sess is None or rt.session_mgr.is_paused_by_operator:
            continue
        try:
            rt.evidence_mgr.try_auto_save(result, sess, rt.current_zone_id)
        except Exception as exc:
            log.debug("auto_save_loop error: %s", exc)


async def _ws_broadcast_loop(rt: AppRuntime) -> None:
    """Broadcast latest live state to all WebSocket clients."""
    interval = rt.settings.ws_broadcast_interval
    while rt.running:
        await asyncio.sleep(interval)
        from app.api import ws_manager, build_live_state
        if ws_manager.has_clients():
            snapshot = build_live_state(rt)
            await ws_manager.broadcast(snapshot.model_dump())


# ---------------------------------------------------------------------------
# Lifespan
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = load_settings()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    log.info("Circuit Sentinal V2 startup — building runtime...")
    rt = build_runtime(settings)
    app.state.runtime = rt

    tasks = [
        asyncio.create_task(_preview_encode_loop(rt), name="preview-encode"),
        asyncio.create_task(_annotated_encode_loop(rt), name="annotated-encode"),
        asyncio.create_task(_auto_save_loop(rt), name="auto-save"),
        asyncio.create_task(_ws_broadcast_loop(rt), name="ws-broadcast"),
    ]

    log.info("Circuit Sentinal V2 ready on %s:%d", settings.app_host, settings.app_port)
    if rt.warnings:
        for w in rt.warnings:
            log.warning("Startup warning: %s", w)

    yield

    log.info("Circuit Sentinal V2 shutting down...")
    rt.shutdown()
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    log.info("Shutdown complete.")


# ---------------------------------------------------------------------------
# App factory
# ---------------------------------------------------------------------------

def create_app() -> FastAPI:
    settings = load_settings()

    app = FastAPI(
        title="Circuit Sentinal V2",
        description="PCB surface-defect inspection backend",
        version="2.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.cors_allow_origin, "http://localhost:3000", "http://127.0.0.1:8000"],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
    )

    from app.api import router
    app.include_router(router, prefix="/api/v1")

    # Serve production React build from web/dist/ when available.
    # API routes (registered above) take priority by registration order.
    if _DIST.exists():
        _assets = _DIST / "assets"
        if _assets.exists():
            app.mount("/assets", StaticFiles(directory=str(_assets)), name="spa-assets")

        _index_html = (_DIST / "index.html").read_text(encoding="utf-8")

        # SPA catch-all — MUST be registered last so API routes win.
        @app.get("/{_full_path:path}", include_in_schema=False)
        async def _spa_fallback(_full_path: str) -> HTMLResponse:
            return HTMLResponse(_index_html)

    return app


# Single module-level app instance for Uvicorn.
app = create_app()
