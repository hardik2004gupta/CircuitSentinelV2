# Circuit Sentinal V2

**CPU-budgeted, reliability-aware live PCB surface-defect inspection research demonstrator.**

A smartphone streams MJPEG video over local Wi-Fi to a Windows laptop. A PCB-trained YOLOv8n detector (OpenVINO FP32 CPU) continuously inspects frames for six bare-board defect classes. An adaptive resource controller keeps total machine CPU ≤50%. FastAPI exposes results and telemetry; SQLite persists evidence; a React frontend provides a cinematic industrial inspection cockpit.

---

## Status

**Phase 10 — COMPLETE** (2026-11-27)

All 10 phases implemented and verified:
- 215/215 backend tests pass
- 8/8 smoke test checks pass
- Production frontend builds without errors
- One-click launcher (`START.bat`) operational
- 30-minute live-camera endurance test pending manual sign-off

---

## Quick Start

```
SETUP.bat      ← run once to install dependencies
START.bat      ← run to launch the system
```

After `START.bat`, the browser opens automatically at `http://127.0.0.1:8000/`.

---

## Stack

| Layer | Technology |
|-------|-----------|
| Language | Python 3.10–3.14 |
| Model runtime | OpenVINO FP32 CPU (PyTorch CPU as dev fallback) |
| Image processing | OpenCV (headless), NumPy |
| Acquisition | OpenCV VideoCapture / MJPEG |
| Resource monitoring | psutil |
| Backend | FastAPI, single Uvicorn worker |
| Persistence | SQLite WAL mode |
| Frontend | React 19 + TypeScript + Vite 8.4 |
| OS | Windows 10/11 |

---

## Hardware Target

- **Laptop:** Windows 11, Intel Core i5 Tiger Lake (tested: Lenovo IdeaPad 5, i5-1135G7)
- **Camera:** Any smartphone MJPEG app (IP Webcam, DroidCam, EpocCam, etc.)
- **Network:** Local Wi-Fi only (never internet-exposed)
- **GPU:** None required

---

## Model

- **Architecture:** YOLOv8n (Ultralytics)
- **Training domain:** PCB bare-board surface defects
- **Classes:** missing_hole, mouse_bite, open_circuit, short, spur, spurious_copper
- **Input size:** 416px
- **Runtime:** OpenVINO FP32 CPU
- **Checkpoint SHA-256:** `4cd8dba8c49c24d3661b7b2ffde0ea30c050a79a7be42a29da4284bc4cf5952a`

> Generic COCO-trained weights are never used as the PCB detector.

---

## Performance (Preliminary — Phase 9)

| Metric | Value |
|--------|-------|
| Inference latency mean | 103 ms |
| Inference latency p95 | 129 ms |
| Quality gate overhead mean | 1.3 ms |
| Application CPU under inference | 36% |
| CPU budget target | ≤50% total system |
| RAM target | ≤4 GB |

---

## Directory Structure

```
├── app/                   Python backend (FastAPI + modules)
│   ├── main.py            Application entry point + SPA serving
│   ├── api.py             REST and WebSocket endpoints
│   ├── config.py          Settings (env-driven)
│   ├── camera.py          MJPEG acquisition
│   ├── detector.py        YOLOv8n / OpenVINO inference
│   ├── scheduler.py       Adaptive CPU resource controller
│   ├── quality.py         Optical quality gate
│   ├── reliability.py     Temporal consistency + decision policy
│   ├── inspection.py      Session management
│   └── database.py        SQLite persistence
├── web/                   React + TypeScript frontend
├── models/                PCB-trained checkpoint + OpenVINO export
├── storage/               SQLite database + evidence JEPGs
├── scripts/               Setup, start, smoke test, export scripts
├── experiments/           Phase 9 research experiment scripts
├── results/               Benchmark JSON outputs
├── docs/                  Architecture, decisions, implementation status
├── START.bat              One-click launcher
├── SETUP.bat              One-time setup
└── .env.example           Configuration template
```

---

## Configuration

Copy `.env.example` to `.env` (done automatically by `SETUP.bat`) and edit as needed:

| Variable | Default | Description |
|----------|---------|-------------|
| `CAMERA_URL` | (empty) | MJPEG stream URL from smartphone |
| `REPORTING_CONF` | `0.30` | Minimum confidence for detection reporting |
| `TARGET_CPU_PCT` | `50` | Total system CPU budget percentage |
| `MAX_DETECTION_FPS` | `8` | Inference rate ceiling |

---

## Running Tests

```powershell
# Backend (215 tests)
.\.venv\Scripts\pytest.exe tests\ -v

# TypeScript check
cd web
npx tsc --noEmit

# Production build
npm run build

# Smoke test (requires running backend)
.\.venv\Scripts\python.exe scripts/smoke_test.py
```

---

## Documentation

| Document | Description |
|----------|-------------|
| `docs/DEMO_GUIDE.md` | Full demo setup and operation instructions |
| `docs/FINAL_RELEASE_REPORT.md` | Phase 10 completion report |
| `docs/IMPLEMENTATION_STATUS.md` | Per-phase implementation status |
| `docs/DECISIONS.md` | Engineering decision log (D-001 – D-043) |
| `Circuit_Sentinal_V2_Architecture.md` | Primary engineering contract |
| `Revised_Live_PCB_Inspection_Proposal.md` | Research objectives |

---

## Research Integrity

- All benchmark figures are measured from actual hardware
- No synthetic metrics are displayed as authentic
- Results labelled PRELIMINARY where short test durations apply
- `NO_DEFECT_OBSERVED` ≠ certified defect-free board
- No automatic board acceptance or certification
