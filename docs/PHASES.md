# Development Phases

All ten implementation phases, their objectives, dependencies, deliverables, and completion criteria. Each phase requires an explicit prompt before beginning.

---

## Phase 0 — Project Initialization, Architecture Understanding and Context Establishment
**Status:** COMPLETE

**Objectives:** Establish permanent operational context. Read both engineering contracts completely. Inspect repository. Create tracking documentation.

**Dependencies:** None.

**Deliverables:**
- `CLAUDE.md` — permanent operational manual
- `docs/IMPLEMENTATION_STATUS.md` — project tracking
- `docs/DECISIONS.md` — engineering decision log
- `docs/PHASES.md` — this file

**Completion criteria:** Both contracts read; repository inventoried; documentation files created; original contracts verified unchanged.

---

## Phase 1 — Project Foundation, Environment Setup and Model Validation
**Status:** PENDING

**Objectives:**
- Set up Python 3.10/3.11 virtual environment with pinned dependencies.
- Locate, verify, or acquire the PCB-trained YOLO checkpoint (`best.pt`).
- Verify class mapping (six defect classes), record SHA-256 hash, run historical test protocol.
- Export model to OpenVINO format (416px, batch 1, static shape).
- Compare OpenVINO output vs PyTorch baseline for accuracy parity.
- Establish hardware baseline: verify CPU, RAM, OS on actual machine.
- Run initial CPU benchmark (headless inference) at 416px.
- Create repository directory structure as per architecture document.
- Create `.env.example` with correct defaults.
- Create basic `config.py` with validated settings.

**Dependencies:** PCB-trained model checkpoint (critical — may block phase if unavailable).

**Expected deliverables:**
- Virtual environment configured, `requirements.txt` written.
- `models/best.pt` verified with recorded SHA-256.
- `models/openvino/` — exported OpenVINO artifacts.
- `models/registry.json` — model metadata.
- `app/config.py` — validated configuration.
- Initial CPU benchmark results documented.

**Completion criteria (Gate A):** Checkpoint and taxonomy verified. Historical baseline reproduced or discrepancy documented. OpenVINO export matches PyTorch output within acceptable tolerance. `requirements.txt` pinned and functional.

---

## Phase 2 — Continuous Live Camera and Inference Pipeline
**Status:** PENDING

**Objectives:**
- Implement `camera.py`: source lifecycle, latest-frame mailbox, reconnection backoff, stale detection, generation IDs.
- Implement `detector.py`: model loading, letterbox preprocessing, OpenVINO inference, NMS, coordinate inverse-mapping to full-frame pixels.
- Implement basic inference loop: continuous fresh-frame processing, exact-frame annotation.
- Verify correct bounding boxes drawn on the exact processed frame.
- Verify no frame duplication, no stale boxes on new frames.
- Test with recorded video file and USB webcam (phone stream optional at this phase).

**Dependencies:** Phase 1 complete; model checkpoint and OpenVINO export available.

**Expected deliverables:**
- `app/camera.py` — acquisition worker with mailbox.
- `app/detector.py` — inference with exact-frame annotation.
- Basic continuous detection demonstrated on a test stream.
- `tests/test_camera.py`, `tests/test_detector.py` (unit tests for key contracts).

**Completion criteria (Gate B partial):** Genuine continuous fresh detections on a test stream. Correct box coordinates. Reconnect and stale state visible. No frame backlog or queue buildup.

---

## Phase 3 — Adaptive CPU Resource Controller
**Status:** PENDING

**Objectives:**
- Implement `scheduler.py`: psutil-based resource telemetry, rolling 5-second average, adaptive FPS control.
- Implement downshift (CPU >45% for 2 samples: reduce rate 25%), upshift (CPU <30% for 5 samples: +0.5 FPS), severe overload handling.
- Implement `THROTTLED_PAUSED` state when minimum rate exceeded.
- Demonstrate adaptive pacing under real CPU load.
- Measure and log actual FPS, CPU utilization, throttle events.

**Dependencies:** Phase 2 complete.

**Expected deliverables:**
- `app/scheduler.py` — adaptive resource controller.
- CPU benchmark results at multiple load levels.
- `tests/test_scheduler.py` — unit tests for hysteresis and overload.

**Completion criteria (Gate C partial):** Measured normalized CPU within target band during normal operation. Downshift and upshift transitions verified. Degraded/paused states tested.

---

## Phase 4 — Optical Quality and Inspection Reliability Engine
**Status:** PENDING

**Objectives:**
- Implement `quality.py`: ROI crop, brightness, blur (Laplacian variance), glare, framing checks on 320px thumbnail. Actionable UI guidance text.
- Implement `reliability.py`: optional temperature scaling, three-frame temporal consistency, decision state machine (DEFECT_FOUND / REVIEW_REQUIRED / RECAPTURE_REQUIRED / NO_DEFECT_OBSERVED / UNAVAILABLE).
- Verify that poor-quality frames skip inference and trigger RECAPTURE_REQUIRED.
- Verify temporal confirmation logic (≥2 of 3 frames).
- Verify correct precedence order of decision states.

**Dependencies:** Phase 3 complete.

**Expected deliverables:**
- `app/quality.py` — quality assessment module.
- `app/reliability.py` — confidence, temporal matching, decision policy.
- `tests/test_quality.py`, `tests/test_reliability.py`.

**Completion criteria:** Quality gate rejects bad frames without running inference. Decision state machine transitions verified against all five states. Temporal confirmation logic unit-tested.

---

## Phase 5 — Inspection Sessions, SQLite and Evidence Management
**Status:** PENDING

**Objectives:**
- Implement `database.py`: SQLite WAL, schema migrations, bounded writer thread, session/evidence/detection/review/telemetry tables.
- Implement `inspection.py`: session lifecycle (IDLE → READY → INSPECTING → PAUSED → FINALIZED), session UUID, board/zone IDs, operator disposition.
- Implement evidence saving: atomic temp-file + rename, database record, path under evidence directory.
- Implement bounded event writer with diagnostics for dropped/failed writes.

**Dependencies:** Phase 4 complete.

**Expected deliverables:**
- `app/database.py` — migrations and writer.
- `app/inspection.py` — session orchestration.
- `storage/` directory structure.
- `tests/test_api.py` — session lifecycle and evidence tests.

**Completion criteria:** Session creates/persists correctly. Evidence JPEG saved with matching database record. Bounded writer drops diagnostics before evidence under overload. Session transitions serialized and idempotent.

---

## Phase 6 — FastAPI Backend and Real-Time Streaming Integration
**Status:** PENDING

**Objectives:**
- Implement `api.py` and `main.py`: all REST endpoints from §5.3, raw + annotated MJPEG feeds, WebSocket `/ws/live`.
- Implement application startup sequence: validate settings → load model → start workers → publish readiness.
- Implement orderly shutdown: drain bounded writer → close DB → close camera → report unsaved records.
- Implement MJPEG fanout (encode once, distribute to multiple clients).
- Implement WebSocket with latest-state semantics, 1 Hz telemetry coalescing, slow-client disconnect.
- Implement stale frame placeholder overlay.
- Run API contract tests.

**Dependencies:** Phase 5 complete.

**Expected deliverables:**
- `app/api.py`, `app/main.py` — complete FastAPI application.
- Verified API endpoint contracts.
- `tests/test_api.py` — REST, MJPEG, WebSocket tests.

**Completion criteria (Gate B complete):** All REST endpoints functional. MJPEG streams deliver correct content. WebSocket delivers latest state on connect. Slow clients handled without queue buildup. Shutdown drains cleanly.

---

## Phase 7 — Cinematic Frontend and Live Inspection Cockpit
**Status:** PENDING

**Objectives:**
- Implement React + TypeScript + Vite frontend following exact design tokens and wireframe from §7.
- Implement all components: `AppShell`, `CameraViewport`, `SessionToolbar`, `VerdictPanel`, `DetectionRegister`, `QualityPanel`, `ComputeBudget`, `TelemetryStrip`, `EventTimeline`.
- Implement WebSocket hook with bounded reconnect, sequence check.
- Implement MJPEG `<img>` switching (raw/annotated without restarting inference).
- Charts at ≤1 Hz with fixed 60–120 sample ring buffer; CSS/SVG only.
- Verify at 1366×768 without scrolling on live view.
- Verify accessibility: keyboard focus, aria-live for meaningful state changes only, WCAG AA contrast.

**Dependencies:** Phase 6 complete. Node LTS + Vite available.

**Expected deliverables:**
- `web/` — complete React frontend.
- Verified live inspection flow in browser.

**Completion criteria (Gate E partial):** Live cockpit shows real telemetry. Camera viewport switches raw/annotated. Verdict panel shows correct state colors. No fake metrics displayed. Responsive at 1366×768.

---

## Phase 8 — History, Reports, Research Laboratory and System Console
**Status:** PENDING

**Objectives:**
- Implement `/history` route: paginated evidence archive with filters.
- Implement `/history/:id` route: session detail, evidence drawer, PDF export.
- Implement `/lab` route: Research Lab showing actual imported experiment results only ("Not evaluated" for absent data).
- Implement `/system` route: runtime settings, stream health, model hash, storage, logs.
- Implement jsPDF or browser print-to-PDF report with model/profile provenance, limitations disclaimer.

**Dependencies:** Phase 7 complete.

**Expected deliverables:**
- Complete multi-route frontend.
- PDF/CSV/JSON export from session evidence.

**Completion criteria:** History browsable with filters. Evidence drawer shows saved image + metadata. PDF report includes model hash and limitations. Research Lab shows "Not evaluated" for absent experiment data.

---

## Phase 9 — Research Experiments and Scientific Evaluation
**Status:** PENDING

**Objectives:**
- Implement `experiments/evaluate.py`: dataset evaluation, per-class AP, recall/FNR, mAP@0.5, mAP@0.5:0.95.
- Implement `experiments/calibrate.py`: temperature scaling on validation data, ECE (15 bins), Brier score.
- Implement `experiments/benchmark.py`: adaptive vs fixed-rate CPU benchmark, FPS/latency/CPU curves.
- Implement `experiments/ablations.py`: single-frame vs temporal, quality gate on/off, 416 vs 640.
- Run experiments E1–E9 as defined in §9.3 of architecture document.
- Produce reproducible CSVs, plots, and research figures.

**Dependencies:** Phase 8 complete. Datasets available (DeepPCB, PCB-Defect V1, PHONE-PCB captures).

**Expected deliverables:**
- `results/` — run manifests, CSVs, plots.
- `registry/` — dataset manifests, calibration metadata.
- Experiment E1–E9 results (or documented limitations where data unavailable).

**Completion criteria (Gate D):** Independent domain evaluation complete. Per-class metrics reported. No train/test leakage. Calibration evaluated. Adaptive vs fixed CPU benchmark run.

---

## Phase 10 — System Hardening, Testing, Documentation and Final Release
**Status:** PENDING

**Objectives:**
- Complete test suite covering all unit, integration, API, UI, performance, and research test cases from §12.
- Create demo replay clip with known labels for development without phone.
- Write `README.md` with setup guide, hardware requirements, limitations.
- Security review: localhost binding, path traversal, payload validation, model provenance.
- 30-minute sustained endurance test with reconnect and background load.
- Verify all five release gates (A–E).
- Final engineering report with trade-offs and stated limitations.

**Dependencies:** Phase 9 complete.

**Expected deliverables:**
- Complete test suite with all gates documented.
- `README.md` and setup guide.
- Demo replay clip.
- Final research figures and report.

**Completion criteria (Gate E complete):** All achievable release gates documented. Limitations and unmet targets reported honestly. No fabricated results.

---

*Phase objectives are consistent with `Circuit_Sentinal_V2_Architecture.md` §13 (implementation roadmap) and §12 (test plan).*
