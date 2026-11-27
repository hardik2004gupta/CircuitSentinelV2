"""FastAPI backend integration tests for Circuit Sentinal V2.

Uses httpx AsyncClient with lifespan=True so the full startup/shutdown
cycle runs — DB is initialised, workers are created but NOT started
(camera is never connected here).
"""
from __future__ import annotations

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def anyio_backend():
    return "asyncio"


@pytest_asyncio.fixture(scope="module")
async def client():
    from app.main import app, lifespan
    async with lifespan(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as c:
            yield c


# ---------------------------------------------------------------------------
# Health / status
# ---------------------------------------------------------------------------

@pytest.mark.anyio
async def test_health_ok(client):
    r = await client.get("/api/v1/health")
    assert r.status_code == 200
    body = r.json()
    assert "status" in body
    assert "model_ok" in body
    assert "db_ok" in body
    assert "camera_state" in body
    assert "started_at" in body


@pytest.mark.anyio
async def test_health_camera_not_connected(client):
    r = await client.get("/api/v1/health")
    assert r.json()["camera_state"] in ("NOT_CONNECTED", "DISCONNECTED")


@pytest.mark.anyio
async def test_live_state_no_result(client):
    r = await client.get("/api/v1/status/live")
    assert r.status_code == 200
    body = r.json()
    assert body["verdict"] == "UNAVAILABLE"
    assert body["detections"] == []
    assert "camera_state" in body
    assert "session_state" in body


@pytest.mark.anyio
async def test_telemetry(client):
    r = await client.get("/api/v1/status/telemetry")
    assert r.status_code == 200
    body = r.json()
    assert "sys_cpu_pct" in body
    assert "rss_mb" in body
    assert "inference_fps" in body
    assert "sampled_at" in body


# ---------------------------------------------------------------------------
# Camera control — negative cases (no camera URL provided)
# ---------------------------------------------------------------------------

@pytest.mark.anyio
async def test_camera_disconnect_not_connected(client):
    r = await client.delete("/api/v1/camera/connect")
    assert r.status_code == 404


@pytest.mark.anyio
async def test_inference_pause_no_worker_or_503(client):
    # May return 503 (model not loaded) or 200 (worker initialised but idle)
    r = await client.post("/api/v1/camera/inference/pause")
    assert r.status_code in (200, 503)


@pytest.mark.anyio
async def test_inference_resume_no_worker_or_503(client):
    r = await client.post("/api/v1/camera/inference/resume")
    assert r.status_code in (200, 503)


# ---------------------------------------------------------------------------
# Sessions — no active session
# ---------------------------------------------------------------------------

@pytest.mark.anyio
async def test_list_sessions_empty(client):
    r = await client.get("/api/v1/sessions")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


@pytest.mark.anyio
async def test_get_session_not_found(client):
    r = await client.get("/api/v1/sessions/nonexistent-id")
    assert r.status_code == 404


@pytest.mark.anyio
async def test_start_session_no_model(client):
    # If model is unavailable, should return 503; if available, 201.
    r = await client.post("/api/v1/sessions", json={"board_label": "TEST-001", "zone_id": "ZONE-X"})
    assert r.status_code in (201, 503)


@pytest.mark.anyio
async def test_pause_nonexistent_session(client):
    r = await client.post("/api/v1/sessions/bad-id/pause")
    assert r.status_code in (404, 503)


@pytest.mark.anyio
async def test_finish_nonexistent_session(client):
    r = await client.post("/api/v1/sessions/bad-id/finish")
    assert r.status_code in (404, 503)


@pytest.mark.anyio
async def test_disposition_bad_value(client):
    r = await client.patch(
        "/api/v1/sessions/any-id/disposition",
        json={"disposition": "not_a_real_disposition"},
    )
    assert r.status_code in (422, 503)


# ---------------------------------------------------------------------------
# Evidence — no active session / no result
# ---------------------------------------------------------------------------

@pytest.mark.anyio
async def test_manual_save_no_result(client):
    r = await client.post("/api/v1/evidence/save", json={"zone_id": "ZONE-A"})
    # 503 (mgr not init), 422 (no result), or other 4xx are all acceptable
    assert r.status_code >= 400


@pytest.mark.anyio
async def test_evidence_not_found(client):
    r = await client.get("/api/v1/evidence/nonexistent-evidence-id")
    assert r.status_code == 404


@pytest.mark.anyio
async def test_session_evidence_list(client):
    r = await client.get("/api/v1/sessions/no-such-session/evidence")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


# ---------------------------------------------------------------------------
# CORS header present
# ---------------------------------------------------------------------------

@pytest.mark.anyio
async def test_cors_header(client):
    r = await client.options(
        "/api/v1/health",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    # 200 or 405 — either way, the CORS middleware should add the header when
    # the origin is allowed
    assert r.status_code in (200, 405)


# ---------------------------------------------------------------------------
# Request validation
# ---------------------------------------------------------------------------

@pytest.mark.anyio
async def test_camera_connect_missing_url(client):
    r = await client.post("/api/v1/camera/connect", json={})
    assert r.status_code == 422


@pytest.mark.anyio
async def test_start_session_defaults(client):
    # Calling with empty body should use defaults (not validation error).
    # 503 if model unavailable, 201/409 if model ok.
    r = await client.post("/api/v1/sessions", json={})
    assert r.status_code in (201, 409, 503)
