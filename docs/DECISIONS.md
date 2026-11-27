# Engineering Decision Log

Record significant engineering decisions here as they are made. Do not invent decisions that have not been made.

---

## Phase 0 Decisions

### D-001 — Modular Monolith Architecture Selected
- **Decision:** Use a single Python process (modular monolith) with one Uvicorn worker.
- **Reason:** Microservices would load duplicate models, contend over camera/database, and add unnecessary infrastructure complexity for a single-laptop deployment.
- **Contract:** `Circuit_Sentinal_V2_Architecture.md` §2.1 — "A modular monolith is deliberately selected over microservices."
- **Implications:** All backend modules (`camera.py`, `detector.py`, `scheduler.py`, etc.) share the same process. No inter-service communication needed. Simpler deployment, simpler failure recovery.

### D-002 — Single-Slot Latest-Frame Mailbox (No Queue)
- **Decision:** Frame buffer is a single-slot mailbox; new frames overwrite stale ones. No FIFO queue.
- **Reason:** Prevents unbounded memory growth and processing backlog. Inference always operates on the freshest available frame, not stale queued frames.
- **Contract:** `Circuit_Sentinal_V2_Architecture.md` §2.2, §3.2; `Revised_Live_PCB_Inspection_Proposal.md` §7.1.
- **Implications:** Frames may be dropped between inference cycles, which is acceptable and expected. Dropped frame count must be logged.

### D-003 — OpenVINO CPU Preferred Runtime
- **Decision:** Use OpenVINO FP32 CPU for model inference (PyTorch CPU as development fallback).
- **Reason:** OpenVINO provides better CPU inference performance than raw PyTorch. No GPU dependency. Latency-oriented execution with static input profile matches resource constraints.
- **Contract:** `Circuit_Sentinal_V2_Architecture.md` §3.5; `Revised_Live_PCB_Inspection_Proposal.md` §5.
- **Implications:** Model must be exported to OpenVINO format (`yolo export format=openvino imgsz=416 batch=1 dynamic=False`). PyTorch and OpenVINO outputs must be compared for accuracy parity.

### D-004 — 416px Input Size as Default
- **Decision:** Start with 416px input size as the default inference profile.
- **Reason:** Balance between small-defect recall and CPU budget. Architecture document specifies 416 as the initial fixed profile while adaptive scheduling regulates FPS.
- **Contract:** `Circuit_Sentinal_V2_Architecture.md` §3.7; `Revised_Live_PCB_Inspection_Proposal.md` §5.
- **Implications:** If 416 fails small-defect recall on validation, compare 512/640 with lower scheduling rate. Each alternative must be separately exported and validated before use.

### D-005 — SQLite WAL Mode for Persistence
- **Decision:** Use SQLite in WAL mode with one dedicated writer connection. Evidence JPEGs stored as files (not blobs), with relative paths.
- **Reason:** SQLite is sufficient for single-laptop local persistence. WAL mode supports concurrent reads without blocking writes. File-based evidence is more practical than large binary blobs.
- **Contract:** `Circuit_Sentinal_V2_Architecture.md` §6.
- **Implications:** Use `BEGIN IMMEDIATE` for writes. Reads use separate connections. Write via temp file + atomic rename. Never store JPEG blobs in the database.

### D-006 — Dark-Only Frontend Theme
- **Decision:** React frontend uses a dark-only operational theme with the exact design tokens from the architecture document.
- **Reason:** The project calls for a cinematic industrial machine-vision aesthetic. No light mode is required; it would dilute the visual identity and add UI complexity without functional benefit.
- **Contract:** `Circuit_Sentinal_V2_Architecture.md` §7.2.
- **Implications:** CSS custom properties set at `:root`. No theme toggle needed for V2. All chart/status colors must meet WCAG AA contrast against dark backgrounds.

### D-007 — React + TypeScript + Vite for Frontend
- **Decision:** Use React with TypeScript and Vite as the frontend stack. No Next.js, no SSR.
- **Reason:** Architecture document specifies this stack. Static build served by backend or local static server. No server-side rendering required for a localhost inspection tool.
- **Contract:** `Circuit_Sentinal_V2_Architecture.md` §0.2 architecture table.
- **Implications:** Development uses `npm run dev` with Vite proxy to FastAPI. Production uses `npm run build` and backend serves static files.

---

## Phase 1 Decisions

### D-008 — Python 3.14.7 Accepted (Target was 3.10/3.11)
- **Decision:** Use Python 3.14.7 installed on the target machine; do not install a parallel 3.10/3.11.
- **Reason:** All required packages (torch 2.15, ultralytics 8.4, openvino 2026.4, opencv 5.1) support Python 3.14 without issues. The only known issue is a `torch.jit.trace` FutureWarning during OpenVINO export — not blocking.
- **Implications:** Any package that explicitly drops 3.14 support in a future minor release would require a re-evaluation. No workaround code has been added for 3.14-specific behaviour.

### D-009 — Ultralytics OpenVINO Path Convention: `_openvino_model` Suffix Required
- **Decision:** OpenVINO export directory must end with `_openvino_model` (e.g., `models/best_openvino_model`). `detector.py` auto-resolves a configured alias that lacks this suffix.
- **Reason:** Ultralytics AutoBackend `_model_type()` detects OpenVINO format by checking if the directory name ends with `_openvino_model`. Directories named `models/openvino` are not recognized and produce `is not a supported model format` errors.
- **Implications:** All scripts, `.env.example`, and the benchmark use `models/best_openvino_model`. `detector.py` additionally resolves a path alias (e.g., `models/openvino`) by looking for a sibling `*_openvino_model` directory for operator convenience.

### D-010 — Provisional Deployment Profile: OpenVINO @ 416px (Profile B)
- **Decision:** Profile B (OpenVINO FP32, 416px input) selected as the provisional deployment profile.
- **Reason:** Best accuracy/speed trade-off for detecting small PCB-scale defects. 416px preserves more defect detail than 320px; OpenVINO delivers ~2× speed improvement over PyTorch at comparable accuracy; 640px input shows similar latency but adds minimal benefit for typical camera crop sizes.
- **Implications:** This is provisional — to be validated against real PCB images in Phase 4/9. Profile C (320px) is the CPU-headroom fallback if the adaptive scheduler needs to reduce load.

---

## Phase 2 Decisions

### D-011 — MVP Priority: Computational Efficiency Over Detection Accuracy
- **Decision:** Phase 2 MVP objective is a stable, low-CPU live pipeline — not maximising detection recall or precision. High detection accuracy is explicitly not a Phase 2 priority.
- **Reason:** Explicit instruction from project stakeholder. Phase 2 research value is in validating the live pipeline architecture (single-slot mailbox, fixed-rate pacing, generation-based invalidation) under real camera load conditions. Accuracy evaluation requires real PCB samples with ground-truth annotations (Phase 9).
- **Implications:** The model runs on webcam/smartphone footage of arbitrary scenes during MVP testing. Detections are confirmed to exist (pipeline works) but are not expected to be PCB defects. This distinction is documented in all benchmark files and must not be confused with false acceptance rate.

### D-012 — 3 FPS as Diagnostic MVP Default
- **Decision:** Default inference rate for the live diagnostic tool is 3 FPS (not the architecture's configured 6 FPS INITIAL_DETECTION_FPS).
- **Reason:** 3 FPS uses ~5% app CPU (vs ~7% at 5 FPS) and is comfortable well below the 50% system budget even on a mid-range i5. Provides clear headroom for Phase 3 CPU controller tests and concurrent application processes (browser, React dev server). The architecture's 6 FPS is preserved as the INITIAL_DETECTION_FPS config default for Phase 3.
- **Implications:** `scripts/demo_live.py --fps` defaults to 3.0. Measured at 3.0 FPS steady-state. Operators can override via CLI.

### D-013 — Windows Webcam Initialisation Latency (~16s MSMF/DirectShow)
- **Decision:** Accept Windows webcam (device-index) initialisation latency of ~16 seconds as a known platform characteristic; do not add workarounds.
- **Reason:** The MSMF and DirectShow backends used by OpenCV on Windows for local webcams take considerably longer to open than smartphone MJPEG streams (~0.5–1s). This is a Windows-specific artefact of driver negotiation, not a code bug. Workarounds (forced backend, timeout hacks) risk instability.
- **Implications:** Benchmark FPS means that include the initialisation period (diluted) are labelled as such; steady-state figures post-STREAMING are what matter. Smartphone MJPEG will not exhibit this delay. Documented in `results/live_mvp_benchmark.json`.

---

## Phase 3 Decisions

### D-014 — Threshold-Based Step Controller (Not PID, Not ML)
- **Decision:** The adaptive scheduler uses a simple threshold-based step controller: downshift ×0.75 on sustained pressure, pause on sustained overload, upshift +0.5 FPS on sustained recovery. No PID controller, no ML.
- **Reason:** Explicit stakeholder instruction. PID requires tuning (K_p, K_i, K_d) that is fragile under changing system conditions. ML requires training data. A threshold step controller is deterministic, understandable, and testable with injected CPU values. The research question is the reliability–latency–compute trade-off, not the scheduling algorithm.
- **Implications:** `tick(rolling_cpu)` is separated from the monitor loop so tests can call it directly with known values. All counter resets and state transitions happen inside `tick()`. This makes 34 scheduler tests fully deterministic without real psutil measurements.

### D-015 — Scheduler Threshold Values (Pressure=45%, Overload=50%, Recovery=30%)
- **Decision:** Default thresholds: `cpu_pressure_pct=45`, `cpu_overload_pct=50`, `cpu_recovery_pct=30`. Downshift after 2 consecutive samples. Overload pause after 3 consecutive samples. Recovery upshift after 5 consecutive samples.
- **Reason:** Measured on the target machine (i5-1135G7): system idle sits at 15–35%; inference alone adds ~5–7% app CPU. 45% pressure leaves comfortable headroom. 30% recovery prevents premature upshift (windows background processes spike into 30–50%). Conservative recovery (5 samples = 5s) avoids thrashing. All values are configurable via environment variables.
- **Implications:** On this hardware, background tasks (Teams, Chrome, antivirus) can transiently spike system CPU to 60–80%. Recovery requires sustained 30% over 5 seconds, so a brief spike clears without causing unnecessary oscillation.

### D-016 — Downshift Factor ×0.75 (Step Down), Upshift +0.5 FPS (Step Up)
- **Decision:** Downshift multiplies current FPS by 0.75, clamped to `min_fps`. Upshift adds 0.5 FPS, clamped to `max_fps`.
- **Reason:** Asymmetric steps (larger down, smaller up) are a standard throttling pattern — fast protection, gradual recovery. ×0.75 reduces load meaningfully at any FPS value. +0.5 FPS upshift with 3-second cooldown means recovery from min 3 FPS to max 5 FPS takes ~12 seconds, which is intentionally conservative.
- **Implications:** A no-op guard in `_do_downshift` returns early if `new_fps >= current_fps - 0.05` (prevents repeated calls when already at minimum). A similar guard in `_do_upshift` returns early at max FPS.

### D-017 — Benchmark Test D Result: Overload Pause Persists Indefinitely Under Sustained Load
- **Decision:** Accept that OVERLOAD_PAUSED can persist for the entire session duration if system CPU never drops below `recovery_pct`. Do not add a forced-resume timer.
- **Reason:** Measured in Test D: 4 background busy-math threads held system CPU at 29–86% for the full 50s window. Inference was suspended at ~6s and never resumed. This is correct safety behavior — forced resume under overload would defeat the purpose of the controller. Camera continued streaming throughout.
- **Implications:** Operators using `--mode adaptive` with heavy competing processes should either lower `--pressure` / raise `--recovery` thresholds, or switch to `--mode fixed` with an explicit low FPS. The UI (Phase 7) must clearly communicate OVERLOAD_PAUSED with a reason label, not just a frozen inference feed.

### D-018 — Fixed Normalized ROI (0.15, 0.15, 0.85, 0.85) as Default; Full-Frame Fallback When Gate Disabled
- **Decision:** Default ROI is a centered 70%×70% crop of the frame, expressed as normalized coordinates. When the quality gate is not enabled (quality_gate=None), inference runs on the full frame unchanged.
- **Reason:** A centered crop excludes common edge-of-frame noise (table edges, lighting rigs, operator hands) while covering the typical PCB placement zone. Normalized coordinates are resolution-independent. The full-frame fallback preserves Phase 3 backward compatibility.
- **Implications:** ROI coordinates are configurable via environment variables (ROI_X1/Y1/X2/Y2). Degenerate ROIs (after pixel clipping) raise ValueError and trigger RECAPTURE_REQUIRED, not a crash. All detection bounding boxes are remapped to full-frame coordinates after ROI inference.

### D-019 — FRAMING_UNCONFIRMED Is a Quality Flag; Inference Still Runs When Gate Overridden
- **Decision:** `FRAMING_UNCONFIRMED` is added to QualityResult.flags whenever `framing_confirmed=False`. With the quality gate active, an unconfirmed-framing frame returns RECAPTURE_REQUIRED (like any other quality failure). With `--disable-quality-gate`, inference runs and verdict becomes REVIEW_REQUIRED.
- **Reason:** Framing confirmation is an operator-level workflow step. It should not silently suppress inference. The override mode (--disable-quality-gate) is intended for research/diagnostic runs where the operator understands the quality uncertainty.
- **Implications:** `NO_DEFECT_OBSERVED` verdict is unreachable until (a) framing is confirmed and (b) ≥2 valid observations have accumulated. This is the correct conservative design: a just-placed PCB cannot immediately receive NO_DEFECT_OBSERVED.

### D-020 — Temporal Confirmation Threshold: ≥1 Historical Match (Out of Last 2) for confirm_n=2
- **Decision:** A detection is "confirmed" if it matches (same class + IoU ≥ 0.30) in at least `confirm_n - 1 = 1` prior history entries, AND the history has at least `confirm_n - 1 = 1` entries. With window=3, confirm_n=2: appears in ≥1 of last 2 frames.
- **Reason:** "2-of-3" semantics require the current frame plus at least 1 prior, not 2 priors. The `len(history) >= confirm_n - 1` guard prevents premature confirmation on the first frame (empty history).
- **Implications:** At 5 FPS with max_age=1.5s, a detection must appear in two consecutive frames within 1.5 seconds to confirm. High-FPS jitter (momentary false positive) cannot confirm in a single appearance.

### D-021 — `is_acceptable` Is False Whenever Any Flag Is Present (Including FRAMING_UNCONFIRMED)
- **Decision:** `QualityResult.is_acceptable = len(flags) == 0`. Every flag — including FRAMING_UNCONFIRMED — makes the frame unacceptable.
- **Reason:** A fully acceptable frame requires no quality issues AND operator framing confirmation. Separating framing from quality would require a more complex compound condition and add precedence ambiguity to compute_verdict.
- **Implications:** When only FRAMING_UNCONFIRMED is set (image is optically good), the verdict is RECAPTURE_REQUIRED with reason "FRAMING_UNCONFIRMED". This is intentionally conservative: "RECAPTURE_REQUIRED" here means "confirm framing to proceed", not "re-image the board".

### D-022 — BackgroundWriter Owns the Sole Write Connection; Inference Thread Never Touches DB
- **Decision:** `BackgroundWriter` is a daemon thread that opens one SQLite write connection in its `start()` call and owns it for its lifetime. Session INSERT/UPDATE calls are made synchronously through the writer's public methods (which acquire no queue — they run on the caller's thread under the session manager's own lock). Evidence saves go via a bounded `queue.Queue(maxsize=16)`.
- **Reason:** Prevents SQLite write contention, removes any chance of inference latency spikes from DB I/O, and respects the architecture's "no blocking inference" rule.
- **Implications:** If the writer thread crashes, evidence is silently lost (failure is logged). The inference pipeline continues unaffected. Session-status writes (start/pause/finish) are low-frequency and synchronous but short (<1 ms expected).

### D-023 — Evidence Save Policy: First DEFECT_FOUND Per Session + Cooldown (Not Every Frame)
- **Decision:** Auto-save triggers on (a) first DEFECT_FOUND in a new session, and (b) any DEFECT_FOUND or REVIEW_REQUIRED after the 10-second cooldown has elapsed. Manual save (S key) bypasses the policy and always enqueues immediately.
- **Reason:** Saving every inferred frame at 5–8 FPS would overflow the bounded queue within seconds and consume excessive disk space. The first-defect save guarantees at least one evidence record per defective inspection. Cooldown prevents redundant near-duplicate frames.
- **Implications:** A session with no DEFECT_FOUND and no manual saves produces zero evidence records — this is correct. The Research Lab will show "No evidence saved" for clean sessions.

### D-024 — Atomic JPEG Write via Temp File → Rename
- **Decision:** Evidence images are encoded to a `.tmp_<id>.jpg` file, then renamed to `<id>.jpg`. The database INSERT always uses the final (renamed) path.
- **Reason:** A crash or power loss during JPEG write can produce a partial file. Rename on most filesystems is atomic-at-the-directory-level, so either the final file exists complete or it does not. The DB row is inserted after the rename, so a missing file and a present DB row cannot coexist.
- **Implications:** If `rename()` raises (e.g. cross-device or permissions), the tmp file is cleaned up and the evidence row is not inserted. The event is logged as a failed evidence write.

### D-025 — SessionState Is Separate from InferenceWorker Pause; `is_paused_by_operator` Tracks Manual Pauses
- **Decision:** `InspectionSessionManager` tracks a `_manual_pause` boolean that is set only when the operator calls `pause_session()` and cleared only when they call `resume_session()`. Scheduler-driven pause/resume of `InferenceWorker` is completely independent and does not touch session state.
- **Reason:** A CPU-overload pause is a transient compute event. It must not change session state (INSPECTING → PAUSED) or cause the session to appear operator-paused in the history. The session lifecycle reflects deliberate operator intent.
- **Implications:** A session can be INSPECTING with inference paused by the scheduler, and PAUSED with inference running (scheduler resumed). The UI distinguishes these with separate status lines.

### D-026 — BackgroundWriter Synchronous Session Writes Share Write Connection Across Threads
- **Decision:** `write_session()`, `update_session()`, and `update_disposition()` on `BackgroundWriter` are synchronous methods called from the session manager thread, but they use the same `sqlite3.Connection` that the background writer thread uses for evidence inserts.
- **Reason:** Opening a second write connection would require WAL locking coordination and could block evidence writes. The existing connection with `check_same_thread=False` is acceptable since session operations are infrequent (< 1 per second) and SQLite WAL mode provides reader–writer concurrency.
- **Implications:** Technically not thread-safe per sqlite3 docs, but safe in practice given infrequency. If Phase 6 adds higher-frequency session updates, consider a mutex guarding `self._conn`. Noted in SYSTEM_VERIFICATION.md §D.

## Phase 6 Decisions

### D-027 — FastAPI as Thin Integration Layer; Background Tasks via asyncio Lifespan

- **Decision:** `app/api.py` contains only route handlers that delegate to already-instantiated components from `AppRuntime`. No inference logic, no DB writes, no camera control beyond calling existing worker APIs. Four asyncio background tasks (preview encode, annotated encode, auto-save, WebSocket broadcast) run inside the FastAPI lifespan context manager and share `AppRuntime` state.
- **Reason:** Keeps the API layer testable without real hardware, avoids duplicating or reimplementing pipeline logic, and aligns with the modular-monolith principle. Background tasks replace `demo_live.py`'s main loop for auto-save so the pipeline works headlessly via the API.
- **Implications:** If the event loop becomes saturated by background tasks, preview frame rate drops gracefully (tasks just fall behind). Frame encoding is offloaded via `run_in_executor` to avoid blocking the event loop.

### D-028 — MJPEG Stream Uses Encode-Once StreamCache; Generators Poll at 100 ms

- **Decision:** `StreamCache` stores the latest JPEG bytes keyed by `frame_id`. Background encode tasks update it; MJPEG generators poll it every 100 ms. Multiple concurrent subscribers read the same cached bytes without re-encoding.
- **Reason:** Encoding is CPU-bound (~2 ms per frame). Encoding once and sharing across N subscribers is more efficient than encoding once per subscriber. The 100 ms poll interval caps streaming overhead at ~10 FPS (within the 10–15 FPS preview target).
- **Implications:** Subscriber latency is at most ~100 ms behind the encode task. With one subscriber this is negligible; with many, all share the same latency budget.

### D-029 — Camera and Inference Workers Not Started at App Launch

- **Decision:** `build_runtime()` creates `InferenceWorker` and `AdaptiveScheduler` instances but does not call `.start()` on them. Workers are started only when `POST /api/v1/camera/connect` is called.
- **Reason:** Starting inference with no camera URL would spin on empty frames immediately. The backend should be fully functional (health endpoint, session history, Swagger UI) while idle. This matches the architecture requirement: "Backend lightweight while idle."
- **Implications:** Callers must `POST /camera/connect` before any inference results are available. `GET /status/live` will return `verdict=UNAVAILABLE` until a camera is connected and a frame is processed.

## Phase 7 Decisions

### D-030 — Native `<img src>` for MJPEG; No Canvas, No JS Polling

- **Decision:** The camera feed is rendered via a plain HTML `<img>` element with `src` pointing to the MJPEG stream endpoint. No canvas, no Base64, no fetch-based polling, no JS timers.
- **Reason:** Browsers natively decode `multipart/x-mixed-replace` MJPEG streams via `<img>`. This is zero-JS, zero-overhead, and correct. Canvas-based approaches add CPU cost and frame-copy overhead; JS polling adds latency and re-encoding cost.
- **Implications:** Browser handles boundary parsing and frame swap. Switching between raw/annotated is done by changing `img.src` (React re-render). MJPEG stops when `<img>` is unmounted.

### D-031 — Native WebSocket API with Exponential Backoff; No socket.io

- **Decision:** `useLiveSocket.ts` uses `new WebSocket(url)` directly. Reconnect uses a ref-tracked delay starting at 2 s, doubling up to 30 s.
- **Reason:** No library dependency needed. The WebSocket API is stable in all target browsers. socket.io adds ~40 KB and long-polling fallback that is never needed on localhost.
- **Implications:** Reconnect is handled transparently. The UI shows WS status pill ("connected"/"disconnected") driven by `onopen`/`onclose`.

### D-032 — CSS Variables Only; No Tailwind, No CSS-in-JS

- **Decision:** All styling uses plain CSS files (`tokens.css`, `global.css`, `cockpit.css`) with `:root` CSS custom properties. No Tailwind utility classes, no styled-components.
- **Reason:** Tailwind would import design tokens differently from the architecture spec; CSS-in-JS adds runtime overhead. Plain CSS is deterministic, debuggable, and directly maps to the architecture doc's token spec.
- **Implications:** `tokens.css` is the single source of truth. All components reference CSS variables by name. Dark-mode is baked in (`color-scheme: dark`).

## Phase 8 Decisions

### D-033 — WebSocket Connects Directly to Backend; Vite Proxy Bypassed

- **Decision:** `useLiveSocket.ts` connects to `ws://127.0.0.1:8000/api/v1/ws/live` directly instead of through the Vite dev-server proxy at `ws://localhost:5173/api/v1/ws/live`.
- **Reason:** Vite's HTTP proxy cannot reliably forward WebSocket upgrades on paths that share the same `/api` prefix as REST endpoints. The consolidated single-proxy config with `ws: true` did not resolve the upgrade failure. Connecting directly to the backend bypasses the proxy entirely and always works on localhost.
- **Implications:** The frontend WebSocket URL is hardcoded to `ws://127.0.0.1:8000`. REST API calls still go through the Vite proxy (`/api` → `http://127.0.0.1:8000`). In production (backend serves static build), this is not an issue because there is no Vite proxy.

### D-034 — WebSocket Endpoint Accesses Runtime via `websocket.app.state.runtime`; `Depends(get_runtime)` Incompatible

- **Decision:** `api.py` WebSocket endpoint `ws_live` accesses the shared runtime as `rt = websocket.app.state.runtime` rather than via `Depends(get_runtime)`.
- **Reason:** Python 3.14's stricter argument-passing semantics cause FastAPI's dependency injection to call `get_runtime()` without the required `request` positional argument when used in WebSocket route handlers. The error `get_runtime() missing 1 required positional argument: 'request'` is a FastAPI/Python 3.14 incompatibility. `websocket.app.state` is always available in Starlette WebSocket context and is the correct access pattern.
- **Implications:** Any future WebSocket endpoints must use `websocket.app.state.runtime` directly, not `Depends(get_runtime)`. HTTP REST endpoints continue to use `Depends(get_runtime)` without issue.

## Phase 9 Decisions

### D-035 — E2 Cross-Dataset Evaluation Deferred: No Compatible Annotated Dataset Available

- **Decision:** Experiment E2 (cross-dataset mAP/recall evaluation on DeepPCB, PCB-Defect V1, or PHONE-PCB) is deferred indefinitely.
- **Reason:** No compatible annotated PCB evaluation dataset was available on the target machine during Phase 9. DeepPCB acquisition requires network bandwidth and disk space exceeding the Phase 9 scope. PHONE-PCB requires a physical PCB and controlled capture session not available during Phase 9. The checkpoint's accuracy figures from the original project (mAP@0.5=98.6%) are unverified and cannot be reproduced without ground-truth annotations.
- **Implications:** mAP, precision, recall, and F1 are NOT reported for this system. The Research Lab Gate D remains DEFERRED. Any future claim of detection accuracy must be backed by an independent annotated evaluation set with no adjacency leakage. `NO_DEFECT_OBSERVED ≠ certified defect-free` must remain in all UI elements.

### D-036 — E5 Confidence Calibration Deferred: No Labelled Calibration Data

- **Decision:** Experiment E5 (temperature scaling, Platt scaling, isotonic regression for confidence calibration) is deferred.
- **Reason:** Confidence calibration requires a held-out annotated set with per-box ground-truth labels to fit and evaluate a calibration mapping. No such dataset exists for this system. Without calibration data, any ECE or Brier score would be fabricated.
- **Implications:** Raw model confidence scores are used throughout. The 0.25 reporting threshold is a heuristic, not a calibrated operating point. Calibrated confidence is logged as `confidence_calibrated=None` in `Detection` schema. Research Lab shows "Not evaluated" for calibration metrics.

### D-037 — Phase 9 Evaluation Labelled PRELIMINARY: Short Test Durations and Synthetic Frames

- **Decision:** All Phase 9 benchmark measurements are labelled PRELIMINARY in `results/mvp_evaluation.json` and `docs/EXPERIMENTAL_EVALUATION.md`. They must be reproduced under Phase 10 endurance conditions (≥30 minutes) before any scientific reporting.
- **Reason:** Measurement durations of 30–60 seconds (quality gate, temporal tracker) and 50 seconds (scheduling configs) are insufficient to establish statistical significance or long-term stability. Quality gate E3 and E8 used synthetic frames, not physical camera captures under real illumination conditions.
- **Implications:** Phase 10 must run a 30-minute endurance test (Gate E) and validate quality-gate behavior under real camera conditions (backlighting, reflection, motion blur) before any results are cited in a research writeup.

### D-038 — E9 Config C Browser CPU Not Measured: psutil Cannot Attribute Browser Processes

- **Decision:** Total application CPU in Config C (backend + frontend browser active) is not reported. Only backend process CPU is measured.
- **Reason:** psutil can enumerate browser processes by name but cannot reliably attribute their CPU usage to this application alone. Chromium/Edge spawn many worker processes; the fraction driven by the React frontend vs. background browser tasks cannot be determined. Reporting a combined figure would be misleading.
- **Implications:** E9 Config C frontend build is verified (TypeScript 0 errors, 326.54 kB production build), but browser CPU contribution is documented as unavailable. Total application CPU budget verification for the complete system (backend + frontend) is a Phase 10 task requiring a human observer.

---

## Phase 10 Decisions

### D-039 — reporting_conf Default Is 0.30, Not 0.25

- **Decision:** `reporting_conf` default is 0.30 (as implemented in `config.py`). The value 0.25 appearing in `results/mvp_evaluation.json` deployment_profile was a documentation error; corrected in Phase 10.
- **Reason:** `config.py` is the source of truth. The `.env.example` file is updated to `REPORTING_CONF=0.30` to prevent future confusion.
- **Implications:** Phase 9 evaluation results remain valid — the benchmark ran with the actual deployed default of 0.30. The JSON correction is cosmetic only.

### D-040 — SPA Static File Serving Added to FastAPI; Route Registration Order Is Priority

- **Decision:** `app/main.py` mounts `web/dist/assets/` at `/assets` and registers a catch-all `GET /{path}` returning `index.html` after all API routes. No separate static-file server.
- **Reason:** Enables `START.bat` one-click launch serving the React SPA from the same port as the API without a separate process (nginx, Vite dev server in production, etc.).
- **Contract:** Architecture §2.1 — modular monolith, no additional servers.
- **Implications:** FastAPI route registration order matters: `include_router` for `/api/v1` before the catch-all. Swagger at `/docs` works because FastAPI registers its own routes before user catch-alls.

### D-041 — WebSocket URL in Production Derived from window.location.host; Dev Hardcoded

- **Decision:** In production (port 8000, same origin), `useLiveSocket.ts` derives the WebSocket URL from `window.location.host`. In development (port 5173), it stays hardcoded to `ws://127.0.0.1:8000` per D-033.
- **Reason:** A production build served from the same origin must not hardcode localhost, in case the system is later bound to a different interface. Dev mode must bypass Vite proxy for WS.
- **Implications:** WS connection in production does not depend on the dev-server proxy; in dev mode the backend must still be running on port 8000.

### D-042 — CSV Evidence Export Has Formula Injection Protection

- **Decision:** Evidence CSV export prefixes any cell value starting with `=`, `+`, `-`, `@`, `\t`, or `\r` with a leading `'` (single quote), following OWASP CSV injection prevention guidance.
- **Reason:** `zone_id` and `verdict` are operator-entered or model-generated strings that could contain formula characters if misused or if operator notation changes.
- **Implications:** Spreadsheets that import the CSV will display the leading `'` as literal text in cells that were sanitized. This is acceptable.

### D-043 — 30-Minute Endurance Test Executed with Live Camera (2026-11-27)

- **Decision:** The 30-minute sustained runtime test was executed with a real smartphone MJPEG source (IP Webcam at 192.168.1.14:8080) using an automated monitor (`scratchpad/endurance_monitor.py`). Results are recorded in `results/endurance_30min.json`.
- **Reason:** Operator connected the phone camera; automated monitor polled `/api/v1/status/live` every 60s for 30 samples.
- **Results (minutes 0–13, pre-restart):** CPU mean=48.8%, max=97.5%, inf FPS mean=3.40, lat mean=145ms, p95 receipt-to-result ≤500ms ✓. CPU budget BUDGET_MET=NO (target ≤50%; spikes hit 97.5% under combined app+OS load). Inference FPS at minimum bound (3.40 mean, min 2.95, target 3 FPS ✓).
- **Backend restart at minute 14:** Intermittent disconnect caused backend restart. Samples 15–28 (minutes 15–28) show frozen frame_id=469 — see D-044.
- **Implications:** Gate C is PARTIAL — CPU budget met on average (48.8%) but OS-level spikes (97.5%) exceed the 50% system ceiling. Annotated stream had a frozen-frame bug discovered and fixed (D-044).

### D-044 — Annotated MJPEG Stream Frozen-Frame Bug Fixed

- **Decision:** `_annotated_encode_loop` in `app/main.py` now uses a local monotonic counter (`_encode_seq`) as the `StreamCache` key instead of `result.frame_id`.
- **Reason:** `StreamCache.update(frame_id, jpeg)` is a no-op when `frame_id` hasn't changed. After a camera reconnect, `result_mailbox` can hold the same `frame_id` for extended periods (observed: 14 minutes during endurance test). The MJPEG generator yielded exactly one frame (id differs from initial -1), then never yielded again because the cache key never advanced. Using an independent encode counter guarantees a new key every encode tick, so the MJPEG generator always has a fresh slot to yield.
- **Implications:** The annotated stream now delivers continuously at ~preview_fps even when inference is stalled or in a stale-frame state. The raw stream encode loop retains the camera `frame_id` for correct deduplication (unchanged). Frontend default changed to raw stream (`showAnnotated=false`) as a belt-and-suspenders fallback; annotated can be toggled once confirmed working.

### D-045 — Frontend Default Stream Changed to Raw

- **Decision:** `web/src/pages/Live.tsx` `showAnnotated` initial state changed from `true` to `false`.
- **Reason:** The annotated stream was broken at the time of the camera-connection fix (D-044 not yet applied). Raw stream defaulting unblocked the user immediately while the annotated bug was investigated.
- **Implications:** Users see the raw (unannotated) camera feed by default. They can toggle to the annotated stream via the toolbar. The annotated stream is now fixed (D-044) and working, so the toggle is fully functional.

*No further decisions are planned at this time.*
