# CIRCUIT SENTINAL V2

## System Architecture & Engineering Specification

**Subtitle:** CPU-Budgeted, Reliability-Aware Live PCB Surface-Defect Inspection  
**Version:** 2.0 — proposed architecture  
**Status:** Implementation specification; performance and research claims pending validation  
**Deployment:** Single Windows laptop + smartphone camera over local network  
**Product direction:** A cinematic, dark industrial machine-vision control console

---

## 0. Executive summary

Circuit Sentinal V2 is a local, continuously operating automated optical inspection (AOI) research demonstrator for bare printed circuit boards. A smartphone acts as the camera, streaming live video over a local network to a laptop. A lightweight PCB-trained YOLO detector identifies six surface-defect classes while a resource controller regulates inference frequency to keep the complete workload near or below half of the laptop's available CPU capacity. An OpenCV quality gate, optional calibrated detection scores and lightweight temporal aggregation improve the usability of the observations. FastAPI exposes inspection results and telemetry; SQLite persists evidence; a visually distinctive React dashboard provides real-time inspection, performance monitoring, review and reporting.

The system uses one neural network, one backend process, one local database and one camera source at a time. The frontend must feel like a premium industrial vision instrument, not a generic admin template, while consuming minimal resources. A fluid raw preview and continuously refreshed annotated inference feed are separate. No GPU, cloud service, large language model or distributed infrastructure is required during operation.

The scientific objective is to measure the reliability–latency–compute trade-off under imaging variation and competing CPU load, not to claim that a new neural-network architecture has been invented. The product is an inspection aid rather than a certified manufacturing acceptance system.

### 0.1 Design authority and provenance

This specification supersedes the live-inspection proposal's implementation defaults where necessary to meet the revised resource constraint. It draws on the user's main `Live_PCB_Inspection_Project_Documentation.md` (26 November 2026), `Project-Proposal-1(1).pdf`, `PCB_Defect_Detection_Presentation (1)(1).pdf`, and `PCB_Defect_Detection_Research_Gap_Documentation (1)(1).pdf` (13 November 2026), plus the revised live-feed proposal in the conversation. The earlier presentation (pages 7–9) reports six classes, mAP@0.5 of 98.6%, F1 of 0.96 and threshold 0.489; these are inherited, unverified historical results, not V2 results. Page 12 shows image-upload inference and page 15 lists live/mobile capture and SQLite as future enhancements. The research document (pages 3–6) distinguishes bare-board and component-assembly inspection and identifies missing checkpoint/split provenance. The new scheduler, state machine, interface contracts and visual design below are proposed engineering decisions, not existing implemented features.

### 0.2 Architecture at a glance

| Layer | Selected implementation |
|---|---|
| Camera | Smartphone IP camera; laptop USB webcam fallback |
| Transport | HTTP MJPEG over trusted LAN |
| Acquisition | OpenCV VideoCapture, latest-frame mailbox |
| Model | Existing PCB-trained checkpoint if suitable; otherwise PCB-trained YOLOv8n |
| Runtime | OpenVINO CPU preferred; PyTorch CPU fallback for development |
| Image processing | OpenCV + NumPy |
| Scheduling | psutil + bounded adaptive frame pacing |
| Reliability | ROI quality checks, validation-derived thresholds, optional temperature scaling, temporal voting |
| API | FastAPI, one Uvicorn worker |
| Live images | Separate raw and annotated MJPEG feeds; one active feed in browser by default |
| Live metadata | WebSocket with latest-state semantics |
| Persistence | SQLite WAL, evidence JPEG files |
| Frontend | React + TypeScript + Vite + CSS/Tailwind, lightweight SVG/Canvas charts |
| Reporting | jsPDF or browser print-to-PDF from persisted evidence |
| Evaluation | Python, NumPy, SciPy, scikit-learn, Matplotlib |

---

## 1. Requirements and scope

### 1.1 Functional requirements

| ID | Requirement | Priority |
|---|---|---|
| FR-01 | Connect to a local smartphone video source and recover from connection loss | P0 |
| FR-02 | Automatically process fresh frames repeatedly while inspection is active; no manual capture required for each inference | P0 |
| FR-03 | Draw defect boxes and labels on the exact processed frame | P0 |
| FR-04 | Provide a fluid raw preview separate from detection refresh rate | P0 |
| FR-05 | Regulate inference frequency to respect a 50% CPU target | P0 |
| FR-06 | Detect poor lighting, blur, glare and insufficient inspection framing; show actionable guidance | P0 |
| FR-07 | Distinguish defect evidence, uncertain results, bad input and no defect observed | P0 |
| FR-08 | Record sessions and selected evidence with timestamps, model/settings provenance and operator feedback | P0 |
| FR-09 | Visualize FPS, CPU, RAM, latency, stale-feed state and detected classes | P0 |
| FR-10 | Search inspection history and export an evidence-based report | P1 |
| FR-11 | Evaluate source, independent physical-defect and mobile-camera domains | P1 |
| FR-12 | Add calibrated confidence and temporal consistency after validation | P1 |
| FR-13 | Compare optional high-resolution inference offline or during paused inspection | P2 |

P0 = core demonstrator; P1 = research/product completion; P2 = optional, never required for continuous live operation.

### 1.2 Defect taxonomy

The deployed model must explicitly map its checkpoint class IDs to the following classes. The order in this table is illustrative; read the actual model metadata and verify labels before launch.

| Class | Visual meaning | Limitation |
|---|---|---|
| Open Circuit | Visible break in a conductive trace | Not an electrical continuity test |
| Short Circuit | Unintended conductive connection | Hidden/internal shorts are out of scope |
| Mouse Bite | Missing material along a trace edge | Small defects may be below optical resolution |
| Spur | Unwanted conductive protrusion | May resemble short or spurious copper |
| Spurious Copper | Unwanted copper material | Requires visible surface contrast |
| Missing Hole | Expected hole absent | Requires sufficient image scale and relevant board design |

Out of scope: PCBA component placement, polarity, solder joints, internal layers, X-ray imaging, electrical test, generic unseen defect detection, autonomous factory-line rejection and production certification. The phone camera cannot reveal defects beyond its optical resolution.

### 1.3 Nonfunctional requirements and acceptance targets

| Metric | Initial target / interpretation |
|---|---|
| Application CPU | <= 50% normalized machine CPU, sustained average in isolation; aim for 40–45% headroom |
| Total system CPU | Prefer <= 50% when background workload permits; throttle or pause when it does not |
| RAM | <= 4 GB combined application footprint on assumed 16 GB machine; lower if actual RAM differs |
| Raw preview | 10–15 FPS at up to 720p |
| Fresh inference | Target 5–8 FPS; fallback 3 FPS; if unattainable, explicitly display degraded mode |
| PC-side result age | Aim p95 <= 500 ms on normal live profile; measure rather than guarantee |
| Capture queue | One frame, overwrite stale frames; no unbounded work queue |
| Disconnect | No old frame presented as current; visible reconnect state |
| Duration | 30-minute sustained test including background load and reconnect |
| Browser | One video decoder by default; charts refreshed at <= 1 Hz; no heavy 3D render loop |

A 50% CPU utilization target is a proxy for resource use, not a hard limit on computational throughput, thermal load, electrical power or GPU use. OS scheduling and competing processes can cause transient excursions. Report the measured definition and compliance separately for application and total CPU.

### 1.4 Hardware planning profile

The earlier discussion identified a Lenovo IdeaPad 5 15ITL05 with assumed Intel Core i5-1135G7 (4 physical cores / 8 logical processors), 16 GB RAM and Iris Xe integrated graphics. Verify CPU, RAM, OS and thermals on the actual machine before locking the profile. The design also supports an 8 GB CPU-only laptop using reduced RAM/preview targets. Use a phone capable of stable close-focus, a desk lamp with diffuse illumination, a stationary board and preferably an improvised overhead stand. Operate on a trusted local network; no internet connection is necessary after dependencies and model weights are installed.

---

## 2. High-level architecture

```mermaid
flowchart LR
    P[Smartphone camera] -->|HTTP MJPEG LAN| C[Capture worker]
    C --> B[Single-slot latest-frame mailbox]
    B --> R[Raw preview encoder]
    B --> S[Adaptive scheduler]
    H[CPU / RAM monitor] --> S
    S --> Q[ROI and quality gate]
    Q -->|Usable| M[PCB-trained YOLO / CPU]
    Q -->|Poor quality| D[Inspection decision policy]
    M --> K[NMS + coordinate mapping + calibration]
    K --> T[Temporal consistency]
    T --> D
    D --> A[Annotated result mailbox]
    D --> E[Bounded event writer]
    E --> DB[(SQLite + JPEG evidence)]
    R --> API[FastAPI]
    A --> API
    H --> API
    DB --> API
    API -->|MJPEG + WebSocket + REST| UI[React inspection console]
    UI -->|Start / stop / review / settings| API
```

### 2.1 Deployment topology

```text
PHONE (camera only)                 LAPTOP (all computation)
┌─────────────────────┐             ┌───────────────────────────────────┐
│ IP-camera app       │  local LAN  │ Python process / Uvicorn (1 worker)│
│ 720p @ 15 FPS       ├────────────►│ Capture | Scheduler | Inference   │
└─────────────────────┘             │ Telemetry | Writer | HTTP/WS API   │
                                    │          │                         │
                                    │       SQLite + local evidence      │
                                    │          │                         │
                                    │ React static build served locally  │
                                    └──────────┬────────────────────────┘
                                               │ localhost browser
                                               ▼
                                     Operator inspection console
```

A modular monolith is deliberately selected over microservices. During development Vite runs a dev server with an API proxy. In deployment the built frontend is served by the local backend or a local static server with same-origin routing. Use a single Uvicorn worker without reload for performance tests; duplicate workers would load duplicate models and contend over the camera/database.

### 2.2 Concurrency and ownership

| Worker | Responsibility | Backpressure rule |
|---|---|---|
| Capture thread | Own camera connection; decode and timestamp frames | Overwrite latest frame; no FIFO backlog |
| Inference thread | Own model instance; preprocess, infer, aggregate, annotate | At most one inference in flight |
| Preview encoder | Encode newest raw frame at capped rate when subscribed | Skip unchanged sequence IDs; no queue |
| Telemetry task | Sample CPU/RAM, update controller and publish health | One sample per second |
| Writer thread | Own SQLite writes and evidence saving | Bounded queue; coalesce/drop diagnostic telemetry first; expose persistence errors |
| API event loop | Serve lightweight REST, WebSocket and cached image data | Never execute model inference on event loop; slow clients receive latest results or disconnect |

Frames published to a mailbox are immutable by convention. Protect reference swaps with a lock or condition variable; downstream annotation modifies a copy. Each subscriber remembers the last sequence ID and only sends new content. Capture shutdown signals, bounded read timeouts and reconnection backoff prevent orphaned workers. No busy-spinning loops.

---

## 3. Detailed acquisition and processing architecture

### 3.1 Camera source and connection lifecycle

Initial configuration: smartphone MJPEG URL such as `http://192.168.1.10:8080/video` (illustrative; use the app's actual address), 1280×720, requested 15 FPS, moderate JPEG quality. A USB webcam device index and recorded video file are fallback/test sources; recorded footage must be labelled REPLAY rather than LIVE.

Source states: DISCONNECTED → CONNECTING → STREAMING → RECONNECTING → STREAMING or ERROR. Explicit stop returns to DISCONNECTED. Use a new source/session generation ID when reconnecting or changing source, and clear temporal history and old displayed results. Reconnect after failure with bounded exponential backoff (1, 2, 4, 8 seconds, cap 10 seconds). Mark the feed stale if no decoded frame arrives for approximately two seconds; tune this limit against the selected camera. Support a read timeout where the backend permits it; verify actual timeout behavior on the installed OpenCV backend.

### 3.2 Frame contract

```python
@dataclass(frozen=True)
class FramePacket:
    source_generation: str
    frame_id: int              # monotonic within generation
    received_monotonic_ns: int # local timestamp after successful decode
    received_utc: str          # display/audit timestamp
    width: int
    height: int
    image_bgr: np.ndarray      # read-only by convention
```

The timestamp is PC-side receipt, not camera exposure time. For each scheduled inference, select only the newest frame whose ID has not been processed. Drop outdated frames instead of catching up. Keep no unbounded image history in memory. If a frame is superseded during inference, its result may be published with the corresponding exact image and age; discard results from a previous generation.

### 3.3 PCB region of interest (ROI)

Start with a fixed rectangular region over the raw camera image. The operator positions the bare PCB or the intended inspection area inside the guide, then confirms framing. Store normalized ROI coordinates, validate their range and crop before model preprocessing. Use the crop at its original resolution, not a crop of the already downscaled model tensor.

OpenCV contour-based automatic cropping and perspective correction are optional after the fixed ROI is stable. An operator-confirmed ROI does not prove that an entire board is visible or defect-free. For large boards, use close-up zones and separate evidence snapshots; do not claim whole-board coverage from a partial view. Store zone IDs and the current ROI in evidence.

### 3.4 Quality assessment

Compute lightweight grayscale quality metrics on a fixed-size ROI thumbnail (e.g. 320 px long edge), so thresholds have a consistent interpretation. Apply blur, brightness and glare metrics before inference. Initial values below are tunable heuristics, not validated limits; the Laplacian threshold in particular changes with scale and texture.

| Metric | Implementation | Initial heuristic | UI instruction |
|---|---|---|---|
| Brightness | Mean grayscale | 40–215 on 0–255 scale | Add/reduce illumination |
| Blur | Variance of Laplacian | Tune around a candidate value of 40 | Stabilize phone / refocus |
| Glare | Fraction of pixels above 250 | Flag above 8% | Change light/camera angle |
| Framing | ROI valid, operator confirmation, optional contour visibility | Valid region, sufficient detail | Reposition / move closer |
| Freshness | Monotonic frame age | Configurable stale timeout | Reconnect or wait |

A bad-quality frame is labelled RECAPTURE_REQUIRED. Skip its model call in production to save CPU; offline experiments may still run inference to quantify robustness without the gate. No old detection should be shown as current if the quality gate rejects the newest inspected frame. Low-quality rejections must remain in coverage and workload denominators, rather than silently disappearing from reported accuracy.

### 3.5 Model selection and export

1. Recover the actual `best.pt`, model variant, training configuration, class mapping, dataset split, and historical metrics. Record SHA-256 of all model artifacts. Run the historical test protocol first where recoverable.
2. Test the existing model at 640 and 416 input with CPU runtime. Reuse if it meets quality and resource targets. If too slow, obtain a PCB-trained YOLOv8n checkpoint with verified provenance, or train/fine-tune one offline. Generic COCO-trained weights are not sufficient.
3. Prefer an OpenVINO CPU export with a static input profile, batch 1, latency-oriented execution, a single stream and initially two inference threads. Verify supported properties using the installed runtime. Configure OpenCV threading conservatively (e.g. one thread) and avoid multiple runtime thread pools. Optional 320/512/640 profiles must each be exported or compiled and validated independently where needed. Do not recompile during live frame processing.
4. Compare outputs against the PyTorch baseline on identical images and preprocessing. Evaluate class mapping, confidence, IoU agreement, recall and p95 latency. If export changes scores materially, refit calibration and thresholds for that exact artifact.

Example export command (adjust for installed Ultralytics version):

```bash
yolo export model=models/best.pt format=openvino imgsz=416 batch=1 dynamic=False
```

If using OpenVINO directly, implement/test letterbox, RGB conversion, tensor normalization, output parsing and class-aware NMS according to the exported model's actual contract. Do not guess output tensor shapes or perform NMS twice. A convenience runtime wrapper is acceptable if it exposes the required threading settings; otherwise configure OpenVINO explicitly. Optional INT8 quantization is deferred until the float model fails the performance gate; it requires representative calibration images and a fresh accuracy comparison.

### 3.6 Inference and coordinates

Input: ROI BGR image. Letterbox to selected input size, convert to model format, infer one image, decode candidates and apply class-aware NMS once. Use a low candidate threshold (starting 0.05–0.10) to retain uncertain candidates for review; choose final thresholds on validation data. Inverse-map model boxes through padding/scale and ROI offset back to full-frame original pixel coordinates; clip boxes and reject invalid geometry. Draw on a copy of that frame. The frontend may show backend-annotated JPEG directly or draw an overlay only when image frame ID equals metadata frame ID.

### 3.7 Resource controller: operational algorithm

Resource consumption is the central systems contribution. A static thread cap alone is insufficient because CPU load changes over time. Sample total machine utilization and the normalized process-tree CPU utilization using psutil. For process CPU percentage measured in core-equivalent units, divide by logical CPU count and account for subprocesses without double-counting. The browser may be difficult to attribute exactly; use an isolated benchmark browser instance, measure its workload separately where feasible, and report total system utilization as well. Prime psutil counters before use.

Use one-second samples and a rolling five-second average. Keep an initial 416 profile fixed while automatically regulating inference FPS. Decrease frequency before changing resolution; changing resolution could materially alter recall and calibration. Use measured inference latency and a minimum interval to avoid overscheduling.

| Setting | Initial default |
|---|---|
| Desired detection FPS | 6 (range 3–8 if viable) |
| Preview cap | 15 FPS (lower to 10 or 5 under overload) |
| Inference threads | 2 |
| CPU target | 40–45% operating band; upper target 50% |
| Downshift | Rolling CPU > 45% for 2 samples: reduce rate by 25% |
| Upshift | Rolling CPU < 30% for 5 samples: add 0.5 FPS, capped at 8 |
| Severe overload | Rolling CPU > 50% for 3 samples: reduce preview and inference, pause if still over budget at minimum |
| Recovery | Resume after total/app CPU below recovery threshold for several samples; show recovery explicitly |
| Cooldown | At least 3 seconds between rate adjustments unless emergency |

```python
# Pseudocode: controller values are proposed, not benchmarked.
if sustained_overload and inference_fps <= min_fps and preview_fps <= min_preview:
    state = "THROTTLED_PAUSED"
    # No queued work; keep health visible and attempt recovery.
elif sustained_overload:
    inference_fps = max(min_fps, inference_fps * 0.75)
    preview_fps = max(min_preview, preview_fps - 5)
elif rolling_cpu > 45 and downshift_ready:
    inference_fps = max(min_fps, inference_fps * 0.75)
elif rolling_cpu < 30 and upshift_ready:
    inference_fps = min(max_fps, inference_fps + 0.5)

period = max(1 / inference_fps, estimated_processing_seconds)
# Worker waits until next eligible time; always fetch latest unprocessed frame.
```

A CPU-only PC can remain above 50% because of unrelated processes even with inference stopped. Never advertise a hard resource guarantee. Log time above budget, number of throttle events, actual FPS, and time paused. A profile is acceptable only if it simultaneously meets the measured detection-quality and resource criteria. If 416 fails small-defect recall, compare 512/640 with lower scheduling rate; if none is viable, require closer ROI imaging or acknowledge the limit.

---

## 4. Reliability and inspection decisions

### 4.1 Detection confidence

Keep raw scores available for traceability. Optional temperature scaling fits a scalar T > 0 to validation predictions using binary negative log-likelihood after one-to-one class-and-IoU matching (e.g. IoU >= 0.5). Clip p to [1e-6, 1 - 1e-6] before computing `sigmoid(logit(p)/T)`. Fit only on a designated calibration split, choose review thresholds on validation, and report ECE (15 equal-width bins, include endpoint 1) and Brier score on held-out test data. If calibration is unavailable or has not demonstrated benefit, show RAW confidence and do not label it calibrated probability. Temperature scaling changes score interpretation but preserves ranking; it cannot by itself solve missed detections. Calibration artifacts must identify checkpoint, runtime, input size, NMS settings, class mapping and domain.

### 4.2 Temporal consistency

For stationary aligned PCB observations, retain the last three successful inference results for the same source generation, session, zone and ROI. Match candidates by class and IoU (initially 0.3–0.5; tune on validation), and mark a detection confirmed when matched in at least two of three observations. A high-confidence single detection remains visible as provisional rather than being silently removed. Any unmatched weak evidence may trigger review. Expire history after a short time (e.g. 1.5 seconds), scene change, source disconnect, changed ROI, new board, quality failure or pause. Use a simple frame-difference check to detect large motion, and request a stable board before aggregation. No tracking claims for freely moving boards. Temporal aggregation is a proposed heuristic; compare it to single-frame inference and report both improvements and regressions.

### 4.3 Decision state machine

```mermaid
flowchart TD
  A[New fresh frame] --> B{Quality and framing valid?}
  B -->|No| C[RECAPTURE_REQUIRED]
  B -->|Yes| D[YOLO candidates]
  D --> E{Confirmed reliable defect?}
  E -->|Yes| F[DEFECT_FOUND]
  E -->|No| G{Uncertain evidence or incomplete observation?}
  G -->|Yes| H[REVIEW_REQUIRED]
  G -->|No| I[NO_DEFECT_OBSERVED]
```

| Decision | Trigger | Operator action |
|---|---|---|
| DEFECT_FOUND | Confirmed candidate meets validation-derived threshold | Inspect highlighted region; save evidence |
| REVIEW_REQUIRED | Ambiguous/provisional detection, conflicting frames, inadequate evidence or unsupported inspection coverage | Inspect manually or recapture |
| RECAPTURE_REQUIRED | Quality or framing fails | Fix camera position, light, focus |
| NO_DEFECT_OBSERVED | Quality valid, ROI confirmed, sufficient stable observations and no candidate under the defined policy | Record observation; not a board pass |
| UNAVAILABLE | No fresh frame, stopped or paused inference | Reconnect/resume; no inference claim |

Precedence: unavailable > invalid input > reliable defect > uncertainty > no defect observed. Distinguish raw camera health from inference health, and distinguish a frame/zone verdict from a finalized board-level session outcome. Never mark an entire board safe because the detector produced zero boxes. Store operator disposition independently (e.g. `pending`, `confirmed_defect`, `operator_cleared`, `inconclusive`) with timestamp and notes. No automatic acceptance certification in V2. Evaluate board-level missed-defective observations separately from detection-level calibration; only compute automatic false acceptance if a future validated acceptance policy actually exists.

### 4.4 Session lifecycle

`IDLE → READY → INSPECTING → PAUSED → INSPECTING → FINALIZED`. On START, create a session UUID and board/zone ID, record immutable model/profile settings, reset counters/history. During INSPECTING, aggregate fresh results continuously. PAUSE explicitly stops inference; raw preview can continue subject to CPU budget. FINALIZE records session end and operator disposition; it does not convert the last frame into a board certification. A source disconnect keeps the session open with UNAVAILABLE state and resets temporal buffers. Starting a new board requires a new session; changing a model or ROI resets relevant evidence or begins a new zone. Session control commands are serialized and idempotent where practical; return HTTP 409 for invalid transitions.

---

## 5. Backend module architecture

| Module | Main responsibilities | Primary interface |
|---|---|---|
| `config.py` | Validated runtime profile; paths and limits | `load_settings()` |
| `camera.py` | Source lifecycle, latest-frame mailbox | `connect()`, `latest()`, `close()` |
| `quality.py` | ROI crop, quality metrics, guidance | `assess(frame, roi)` |
| `detector.py` | Model loading, preprocessing, inference, coordinates | `predict(roi_image)` |
| `scheduler.py` | Resource telemetry and adaptive pacing | `next_interval()`, `update(load)` |
| `reliability.py` | Confidence scaling, temporal matching, decision | `decide(candidates, quality, context)` |
| `inspection.py` | Session orchestration and result publishing | `start()`, `pause()`, `finish()`, `latest_result()` |
| `database.py` | Migrations, bounded writer, queries and evidence | `save_event()`, `list_sessions()` |
| `api.py` | REST, MJPEG, WebSocket and static frontend | FastAPI router |
| `main.py` | Lifespan initialization and orderly shutdown | `app` |

### 5.1 Application startup

1. Validate settings, initialize SQLite schema and writable evidence directory.
2. Load exactly one model; verify class mapping and profile metadata; warm up on sample inputs without recording them as inspection results.
3. Start writer, telemetry and capture/inference services in FastAPI lifespan; initially leave camera disconnected and inference stopped unless explicitly configured.
4. Publish readiness only when model and storage are available. Allow a degraded camera state separately from application readiness.
5. Shutdown: reject new session commands, signal workers, close capture, drain bounded durable event queue with timeout, commit and close DB, report unsaved records if any.

### 5.2 Inference result data contract

```json
{
  "schema_version": 1,
  "session_id": "inspection-uuid",
  "source_generation": "camera-generation-uuid",
  "frame_id": 1842,
  "received_at": "2026-11-26T18:20:00Z",
  "image": {"width": 1280, "height": 720, "roi": [0.20, 0.10, 0.80, 0.90]},
  "model": {"name": "pcb-yolov8n", "runtime": "openvino", "input_size": 416},
  "quality": {"brightness": 123.2, "blur": 96.4, "glare_fraction": 0.02, "flags": []},
  "detections": [
    {"class_id": 0, "class_name": "open_circuit", "xyxy": [281, 190, 301, 216],
     "confidence_raw": 0.91, "confidence_calibrated": null, "confirmed": true}
  ],
  "verdict": "DEFECT_FOUND",
  "reason_codes": ["CONFIRMED_DETECTION"],
  "timing_ms": {"queue_age": 12, "quality": 2, "model": 118, "postprocess": 5, "encode": 8},
  "evidence_saved": false
}
```

All numbers in this example are illustrative, not observed metrics. Coordinates are full source-image pixels. Null calibrated confidence indicates raw-only mode. Use enumerated status/reason codes and a schema version so UI and backend remain compatible.

### 5.3 REST API contract

Prefix `/api/v1`. All configuration changes are validated; reject malformed payloads with 422. Requests are local by default.

| Method | Route | Purpose |
|---|---|---|
| GET | `/health` | App readiness, model, camera, DB and worker status |
| GET | `/config` | Effective runtime settings, read-only model metadata |
| PATCH | `/config` | Update allowed limits/ROI; reject incompatible changes during active session |
| POST | `/camera/connect` | Connect to allowlisted source with URL/device configuration |
| POST | `/camera/disconnect` | Close source, invalidate results |
| GET | `/camera/status` | Source, frame age, resolution, errors |
| POST | `/sessions` | Start a session with board label and optional zone |
| POST | `/sessions/{id}/pause` | Pause inference |
| POST | `/sessions/{id}/resume` | Resume and reset temporal state |
| POST | `/sessions/{id}/finish` | Finalize session and operator disposition |
| GET | `/sessions` | Paginated, filtered history |
| GET | `/sessions/{id}` | Session summary and evidence list |
| GET | `/results/latest` | Latest result metadata or explicit unavailable state |
| GET | `/stream/raw` | Capped raw MJPEG feed |
| GET | `/stream/annotated` | MJPEG of exact processed images |
| GET | `/telemetry` | Current CPU/RAM/FPS/latency/load state |
| POST | `/sessions/{id}/evidence` | Save current matching frame or return stale/conflict error |
| GET | `/evidence/{id}/image` | Serve authorized local evidence by database ID |
| POST | `/evidence/{id}/review` | Record operator disposition and notes |
| GET | `/sessions/{id}/export` | Structured JSON/CSV report data for PDF generation |
| GET | `/research/runs` | Read completed experiment metadata and aggregate metrics |
| WS | `/ws/live` | Latest result, telemetry, session and camera state updates |

MJPEG uses `multipart/x-mixed-replace; boundary=frame`. Encode a result once and fan it out from a cached immutable JPEG. Do not repeatedly encode unchanged frames per connected client. Include frame IDs in metadata and optionally multipart headers; ordinary browser `<img>` does not expose multipart headers, so the annotated feed contains server-rendered boxes, while metadata is clearly latest-state and not used for pixel overlay unless synchronized through an explicit frame protocol. Send a neutral placeholder for invalid/stale streams where feasible and overlay a visible stale indicator client-side. The default browser subscribes to only one feed; switch between raw and annotated rather than decoding both continuously.

WebSocket message envelope: `{ "type": "result|telemetry|camera|session|error", "seq": 123, "timestamp": "...", "data": {...} }`. On connect/reconnect, send the current state snapshot. Coalesce telemetry to 1 Hz and keep result updates latest-only; disconnect slow clients rather than accumulate queues. The UI must mark data stale if its heartbeat stops. Use REST as fallback for status, not high-rate polling. API handlers return structured errors `{code, message, retryable}`; never expose tracebacks or credentials in the browser.

---

## 6. Persistence and evidence architecture

SQLite in WAL mode with foreign keys enabled, a short busy timeout and one dedicated writer connection; reads use separate connections. Store selected evidence JPEGs as files, not large blobs. Use relative paths under an application-owned evidence directory; generate file names from IDs, never user-supplied paths. Write via temporary file and atomic rename, then insert record; handle cleanup of orphaned files after crash. Use UTC timestamps for audit and monotonic clocks for durations.

```sql
CREATE TABLE sessions (
  id TEXT PRIMARY KEY,
  board_label TEXT NOT NULL,
  started_at TEXT NOT NULL,
  finished_at TEXT,
  status TEXT NOT NULL,
  operator_disposition TEXT NOT NULL DEFAULT 'pending',
  model_sha256 TEXT NOT NULL,
  profile_json TEXT NOT NULL,
  notes TEXT
);
CREATE TABLE evidence (
  id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL REFERENCES sessions(id),
  source_generation TEXT NOT NULL,
  frame_id INTEGER NOT NULL,
  zone_id TEXT,
  captured_at TEXT NOT NULL,
  verdict TEXT NOT NULL,
  quality_json TEXT NOT NULL,
  timing_json TEXT NOT NULL,
  image_path TEXT,
  reason_codes_json TEXT NOT NULL,
  UNIQUE(session_id, source_generation, frame_id)
);
CREATE TABLE detections (
  id INTEGER PRIMARY KEY,
  evidence_id TEXT NOT NULL REFERENCES evidence(id) ON DELETE CASCADE,
  class_id INTEGER NOT NULL,
  class_name TEXT NOT NULL,
  x1 REAL NOT NULL, y1 REAL NOT NULL, x2 REAL NOT NULL, y2 REAL NOT NULL,
  confidence_raw REAL NOT NULL,
  confidence_calibrated REAL,
  confirmed INTEGER NOT NULL
);
CREATE TABLE reviews (
  id INTEGER PRIMARY KEY,
  evidence_id TEXT NOT NULL REFERENCES evidence(id),
  reviewed_at TEXT NOT NULL,
  disposition TEXT NOT NULL,
  notes TEXT
);
CREATE TABLE telemetry (
  id INTEGER PRIMARY KEY,
  session_id TEXT REFERENCES sessions(id),
  sampled_at TEXT NOT NULL,
  app_cpu_pct REAL, system_cpu_pct REAL, rss_mb REAL,
  preview_fps REAL, inference_fps REAL, p95_latency_ms REAL,
  controller_state TEXT
);
CREATE INDEX idx_evidence_session_time ON evidence(session_id, captured_at);
CREATE INDEX idx_sessions_started ON sessions(started_at);
```

Record session start/end, first confirmed defect or meaningful state change, operator-requested snapshots, and review-required evidence with a cooldown to avoid near-duplicate files. Store telemetry at one-second intervals during benchmark runs; normal sessions can use lower frequency. Avoid writing every raw video frame. Keep bounded diagnostic counters for dropped frames/events and persistence errors. If disk is full, continue showing live inference where possible with an explicit NOT SAVED indicator; never claim a successful report. Default retention: up to 2 GB evidence quota, manual archive/delete of completed sessions with confirmation, no silent deletion of selected evidence. Reports include exact model/profile, time range, zone, observations, quality warnings, operator disposition and limitations. Repeated detections over a video are not unique physical defects; counts displayed as current-frame boxes or explicitly deduplicated within a stable zone.

---

## 7. Frontend: visual identity and product experience

### 7.1 Creative direction — THE SENTINAL CONTROL ROOM

A cinematic, high-end optical inspection workstation: matte black instrument surfaces, high-contrast technical typography, thin etched grid lines, calibrated metallic depth, crimson accents, and a camera-first composition. The aesthetic should feel like advanced semiconductor metrology equipment, a mission-control interface and editorial product design fused together. It must not look like an ordinary blue-purple AI SaaS dashboard. No excessive gradients, decorative glassmorphism or fake technical readouts. The video is the hero; all other components explain what the system sees, whether it can be trusted, and how much compute it consumes.

Use a dark-only operational theme, with an optional reduced-motion setting. The interface should remain usable on a 1366×768 laptop without requiring desktop-page scrolling for the principal live workflow. Secondary pages may scroll. Fullscreen mode maximizes the inspection surface, not decorative content. Prioritize compact navigation and clear visual hierarchy.

### 7.2 Design tokens

```css
:root {
  color-scheme: dark;
  --void: #090A0B;
  --canvas: #101214;
  --panel: #15181B;
  --panel-raised: #1B1E21;
  --line: #30343A;
  --text: #F2F3F4;
  --muted: #A0A6AD;
  --accent: #E85B35;
  --defect: #FF5B60;
  --review: #F4B85C;
  --healthy: #61D6A0;
  --offline: #9CA3AF;
  --radius: 8px;
  --space: 8px;
  --font-ui: 'Inter', system-ui, sans-serif;
  --font-display: 'Space Grotesk', system-ui, sans-serif;
  --font-mono: 'IBM Plex Mono', ui-monospace, monospace;
}
```

Font assets may be locally hosted under appropriate licenses; system fallbacks must work offline. Use tabular numerals for metrics; display headlines in a compact geometric font, ordinary UI in Inter, and technical IDs/telemetry in monospace. Small text minimum 12 px, body 14 px, metric numbers 24–36 px, clear visible focus outlines and WCAG AA contrast targets. Red denotes actual defect or error, amber denotes uncertainty, green denotes healthy connection/valid input — never use green to imply a certified board pass. Pair status colors with labels and icons. Use restrained 120–180 ms transitions, reduced-motion media query, and no flashing status effects. Decorative CSS grid texture is static and low opacity; video and overlays stay unobscured.

### 7.3 Desktop live cockpit wireframe

```text
┌───────────────────────────────────────────────────────────────────────────────────────────────┐
│ CS / V2    CIRCUIT SENTINAL        OPTICAL INSPECTION SYSTEM       LOCAL ●   00:04:23    [⚙] │
├──────┬─────────────────────────────────────────────────────┬──────────────────────────────────┤
│ LIVE │ SESSION  CS-0021   /   PCB-07   /   ZONE A            │ INSPECTION VERDICT               │
│      │ [Connect] [Start] [Pause] [Finish]    RAW | DETECTION  │ ● DEFECT FOUND                  │
│ HIST ├─────────────────────────────────────────────────────┤ 02 current-frame detections      │
│      │ CAMERA 01  •  1280×720   /  frame #1842              ├──────────────────────────────────┤
│ LAB  │ ┌─────────────────────────────────────────────────┐ │ DETECTION REGISTER               │
│      │ │          LIVE PCB CAMERA SURFACE                │ │ 01  OPEN CIRCUIT    0.91         │
│ SYS  │ │        ┌─────────────┐                          │ │     Confirmed · Zone A          │
│      │ │        │  DEFECT 01  │  overlay on exact image  │ │ 02  MOUSE BITE      0.87         │
│      │ │        └─────────────┘                          │ │     Provisional                 │
│      │ │      [ROI corner guide + coordinate markers]    │ ├──────────────────────────────────┤
│      │ └─────────────────────────────────────────────────┘ │ OPTICAL QUALITY                 │
│      │ [Fit] [Fullscreen] [Save evidence]   AGE  132 ms    │ Focus ━━━━━━━  Illumination OK   │
│      ├─────────────────────────────────────────────────────┤ Glare  2%      Framing confirmed  │
│      │ INFERENCE 6.2 FPS   CPU 37% / 50%   RAM 1.8 GB      ├──────────────────────────────────┤
│      │ p95 178 ms           RATE CONTROLLER • BALANCED    │ RECENT EVENTS / OPERATOR REVIEW  │
│      │ ─── CPU sparkline ───  ─── latency sparkline ───     │ 18:20:00  Defect observation      │
├──────┴─────────────────────────────────────────────────────┴──────────────────────────────────┤
│ MODEL PCB-YOLOv8n / OV-CPU   PROFILE 416   THREADS 2   DB ONLINE     OBSERVATION ≠ CERTIFICATION │
└───────────────────────────────────────────────────────────────────────────────────────────────┘
```

All wireframe numbers are placeholders for illustrating hierarchy. Production starts with dashes/empty states and binds real telemetry. Layout: 64 px navigation rail, 56 px top bar, central camera around 65–72% of remaining content width, right inspector 300–360 px, bottom telemetry band 100–145 px. Use CSS grid `minmax(0, 1fr)` and adaptive breakpoints. At 1366×768 collapse noncritical inspector sections into tabs and retain full camera/controls; on narrow devices use vertically stacked panels. Camera aspect ratio follows the actual source; letterbox rather than stretch. Use a distinctive angular CS monogram, restrained corner brackets around viewport and section headers with index numbers (01 / OPTICS, 02 / INFERENCE, 03 / EVIDENCE). Avoid gradients or animations directly over the video.

### 7.4 Routes and user journeys

| Route | Purpose | Key interface blocks |
|---|---|---|
| `/` | Live inspection (default) | Connection/setup, session controls, camera, verdict, detection register, quality guidance, resource metrics |
| `/history` | Evidence archive | Date/board/class/verdict filters, paginated table, empty/loading states |
| `/history/:id` | Session detail | Timeline, selected evidence, defect table, review notes, PDF export |
| `/lab` | Research and reliability | Offline experiment selector, domain comparison, per-class recall/FNR, calibration and CPU plots |
| `/system` | System console | Runtime settings, device information, stream health, model hash, storage and logs |

Opening the app: show disconnected camera and model readiness, not a fabricated board image. Connect dialog accepts an approved LAN IP-camera URL or webcam. Once connected, preview appears; operator sets ROI and enters board label; START activates continuous detection. Switching raw/detection view never restarts inference. PAUSE leaves visible status, disables misleading current inference display. SAVE EVIDENCE persists the exact matching result frame and confirms only after backend success. Review opens an evidence detail drawer with original image if saved, annotated image, scores and notes. FINISH confirms operator disposition; history remains accessible offline. Research Lab shows actual imported/completed results with domain, sample count and profile labels; show “Not evaluated” instead of synthetic metrics.

### 7.5 Component inventory

| Component | Behaviour and visual treatment |
|---|---|
| `AppShell` | Compact rail, top system bar, grid layout, keyboard navigation |
| `CameraViewport` | One MJPEG image, raw/detection switch, fullscreen, offline placeholder, stale overlay, ROI guide in raw mode |
| `SessionToolbar` | Start/pause/resume/finish, board label, zone, source status, disabled states |
| `VerdictPanel` | Dominant textual status with semantic color and reason; no fake PASS badge |
| `DetectionRegister` | Current-frame candidates, class, raw/calibrated score tag, confirmation and selected evidence |
| `QualityPanel` | Focus/brightness/glare indicators and one concrete recapture instruction |
| `ComputeBudget` | CPU utilization vs target line, throttled/degraded state, measured app/system distinction |
| `TelemetryStrip` | Inference FPS, preview FPS, p95, RAM, short sparkline buffers |
| `EventTimeline` | Recent meaningful state changes with timestamps; virtualize if large |
| `EvidenceDrawer` | Stored image, metadata, review form, export |
| `ResearchCharts` | Actual dataset/run comparison, confidence bins and compute trade-off plots |
| `SystemSettings` | Validation-backed controls with pending/success/error feedback |

### 7.6 Frontend state and performance architecture

Use React hooks and a small Context/reducer (or existing state management if already present); keep remote telemetry separate from control form state. WebSocket hook owns one connection with bounded reconnect delay, sequence check and cleanup. Use `React.memo` for static panels, update high-rate state in isolated components, and update charts at <= 1 Hz with a fixed 60–120 sample ring buffer. Use CSS/SVG for small graphs and avoid rerendering the entire page for every JPEG. MJPEG `<img>` is managed by browser, not converted to Base64 in React state. No 3D scene, particle animation, GPU-heavy blur backdrop, continuously running shader or autoplay decorative video. For initial build, simple CSS transitions plus static vector icons are enough; add a brief boot reveal only if performance testing confirms negligible cost and reduced-motion preference is respected.

Accessibility: keyboard-visible focus, labelled buttons, aria-live polite announcements only for meaningful status changes (not every frame), accessible text summaries for charts, no color-only cues, Escape to close drawers/fullscreen, and 44 px interactive hit areas where layout permits. Support device/browser zoom and responsive text wrapping. All data values come from backend or persisted experiment files; any design/demo fixtures must be visibly marked DEMO and never mixed with actual inspection records.

### 7.7 Frontend folder structure

```text
web/src/
├── app/              # shell, routing, global styles
├── pages/            # Live, History, SessionDetail, Lab, System
├── components/       # viewport, verdict, quality, telemetry, controls
├── hooks/            # useLiveSocket, useCamera, useSession, useTelemetry
├── api/              # typed fetch client and endpoint contracts
├── types/            # result, session, telemetry, settings schemas
├── styles/           # design tokens, responsive grid, motion
└── utils/            # format timestamps, units, confidence, error codes
```

---

## 8. Timing, monitoring and resource benchmarks

Capture monotonic receipt time after decode; record frame selected, quality done, preprocessing done, runtime inference start/end, post-processing done, JPEG encoded, result published. Queue age = selected minus received; model-only = inference end minus start; PC-side pipeline latency = result published minus received. Do not call queue age transfer latency; network/exposure-to-PC delay is not measured by PC timestamps. For phone-to-screen measurement, use a separate optical timing experiment (e.g. film a visible timer and the displayed output together) with stated uncertainty. Report median and p95, not just mean. Fresh inference FPS counts unique processed frames per wall-clock interval; quality-only rejections and preview FPS are separately counted. CPU and RAM charts must include measurement windows and units.

Benchmark profiles: (A) existing model 640 CPU, (B) existing/nano 416 OpenVINO, (C) same model fixed-rate inference, (D) same model adaptive controller; if testing alternative input sizes, separately measure recall and recalibrate. Run 50-frame warmup, then at least three comparable 5–10 minute trials and one 30-minute endurance run, using a repeatable recorded stream for scheduling comparisons and a real phone stream for final integration. Include quiet-system and controlled background-load phases, with identical video and frame schedule controls as appropriate. Record AC/battery mode, CPU model, logical cores, RAM, OS, runtime versions, temperature if available, camera size and codec, thread count, model hash, source and browser condition. Compare headless vs open-dashboard resource use. Metrics: mean/p95 CPU, percent time above budget, actual fresh FPS, queue age, dropped frames, pause fraction, RAM peak, p50/p95 latency and per-class recall. Report trade-offs, not only successful runs.

---

## 9. Dataset and research architecture

### 9.1 Domains

| Dataset | Role | Valid interpretation |
|---|---|---|
| DeepPCB | Recover source training/validation/test provenance | Source-domain detector baseline |
| PCB-Defect V1 or verified compatible independent dataset | Frozen external test, optionally separate target calibration subset | Generalization to independent physically fabricated defects; scanner imagery is not live factory imagery |
| PHONE-PCB print recapture | Controlled repeated camera captures of printed benchmark layouts | Print-and-recapture domain shift, not genuine physical-defect validation |
| PHONE-PCB physical | Verified physical defective and normal bare boards where available | Actual mobile physical-board observations; annotate with verified evidence |

Use 20–30 distinct layouts/specimens if feasible, with six conditions: normal, dim, glare, blur, near/far or oblique (separate conditions if time permits). Aim for 5–10 frames per specimen/condition, not hundreds of nominally independent specimens. Record phone, resolution, distance, exposure, light setup, board/layout ID, capture type and annotation provenance. Entire board/layout and source image families stay within one split, including printed copies and crops. Freeze independent test subsets before tuning. Use a versioned manifest with image hash, board group, source, label path, condition, split, annotations and excluded reason. Align cross-dataset labels only when definitions are verified; do not silently map missing pad or pinhole to missing hole. Report unmatched classes and excluded images, including potential false-positive implications. Include verified defect-free boards for false-alarm evaluation. If genuine physical defects cannot be sourced, state that limitation and avoid claiming mobile physical-defect performance.

### 9.2 Research gaps (revised priorities)

| Gap | V2 action | Evidence |
|---|---|---|
| G1 synthetic-to-real | Test on independent physically fabricated defects | Per-class and domain recall/FNR |
| G2 cross-dataset transfer | Frozen external test with verified class map | Dataset register and domain results |
| G3 few-shot adaptation | Deferred | Future work only |
| G4 small defects | ROI and 416 vs 640 comparison; optional offline tiling | Recall by box area/size, latency |
| G5 confidence reliability | Detection-level calibration, review and missed-defect analysis | ECE, Brier, risk/coverage |
| G6 open set | Deferred; no unknown-defect claim | Limitations |
| G7 camera/lighting | Controlled mobile imaging conditions | Paired condition metrics |
| G8 efficiency | Adaptive live scheduling and CPU benchmarks | Resource–FPS–latency curves |
| G9 imbalance | Per-class precision/recall/FNR and support | Class-level reports |
| G10 traceability | Session, evidence and operator review | SQLite, reproducible export |

### 9.3 Research questions and ablations

RQ1: How does source-trained detector performance change across independent physical-defect and phone-capture domains? RQ2: How do image quality and input resolution influence recall and false-negative rate? RQ3: Does adaptive CPU scheduling reduce budget violations compared to fixed-rate live inference while preserving useful throughput and defect observations? RQ4: Do quality gating, score calibration and temporal aggregation improve the inspection-review trade-off at comparable coverage?

| Run | Configuration / comparison |
|---|---|
| E1 | Historical checkpoint, source split, reproduce baseline |
| E2 | Frozen model, external compatible classes, no target training |
| E3 | Same model across mobile conditions; paired specimen analysis |
| E4 | 416 vs 512/640 and ROI vs full frame; recall by size |
| E5 | Raw vs calibrated predictions on held-out data |
| E6 | Single-frame vs three-frame aggregation; count missed and false observations |
| E7 | Fixed detection rate vs adaptive schedule under identical load and video |
| E8 | Quality gate on/off with all rejects counted; measure coverage and risk |
| E9 | Headless vs cockpit open; 30-minute sustained live test |

To avoid confounding, compare scheduler variants using the same model and thresholds. Compare on recorded video with known ground truth, not only independently sampled detections; include intervals where a transient defect is not observed due to frame skipping. For temporal tests, use video sequences with board identities and known ground truth; keep board-level bootstrap confidence intervals and report small-sample limitations. Do not treat frames as independent physical specimens. AP validation uses a suitably low score floor and standard evaluator, while operational precision/recall uses fixed validation-derived thresholds. Report mAP@0.5, mAP@0.5:0.95, precision, recall, FNR = FN/(TP+FN), per-class support, and small-defect recall. Detection calibration uses only retained/matched candidate correctness; missed detections are accounted for separately. Inspection coverage = fraction receiving a conclusive observation under the policy, with review/recapture/unavailable separately enumerated. Report fraction of defective boards with no defect observed, both unconditional and among conclusive observations. Report review workload and denominators. No-defect-observed is not an auto-pass; do not report an invented false-acceptance rate. If results fail hypotheses, report them honestly.

---

## 10. Repository, configuration and execution

```text
circuit-sentinal-v2/
├── app/
│   ├── main.py
│   ├── config.py
│   ├── camera.py
│   ├── quality.py
│   ├── detector.py
│   ├── scheduler.py
│   ├── reliability.py
│   ├── inspection.py
│   ├── database.py
│   └── api.py
├── web/                       # React/Vite frontend
├── models/
│   ├── best.pt                 # verified PCB-trained weights, not included yet
│   ├── openvino/               # exported model artifacts
│   └── registry.json           # hashes, runtime, class mapping, profiles
├── data/                       # ignored by git, manifests tracked separately
├── experiments/
│   ├── evaluate.py
│   ├── calibrate.py
│   ├── benchmark.py
│   └── ablations.py
├── registry/                   # dataset manifests and calibration metadata
├── results/                    # run manifests, CSVs, plots
├── storage/                    # SQLite + evidence, ignored by git
├── tests/
│   ├── test_quality.py
│   ├── test_scheduler.py
│   ├── test_reliability.py
│   ├── test_camera.py
│   └── test_api.py
├── docs/
├── .env.example
├── requirements.txt
└── README.md
```

Suggested environment: Python 3.10/3.11 virtual environment, verified compatible versions of Ultralytics, OpenVINO, OpenCV, NumPy, FastAPI, Uvicorn, psutil, SciPy, scikit-learn and Matplotlib. Pin tested versions after first successful installation; prefer headless OpenCV for web deployment, do not install both OpenCV distributions in one environment. Node LTS compatible with installed Vite. Example settings:

```dotenv
APP_HOST=127.0.0.1
APP_PORT=8000
CAMERA_URL=http://192.168.1.10:8080/video
MODEL_PATH=models/openvino
MODEL_INPUT_SIZE=416
INFERENCE_THREADS=2
CPU_TARGET_PCT=50
INITIAL_DETECTION_FPS=6
MIN_DETECTION_FPS=3
MAX_DETECTION_FPS=8
PREVIEW_FPS=15
STALE_FRAME_SECONDS=2
CANDIDATE_CONF=0.05
DB_PATH=storage/inspections.db
EVIDENCE_DIR=storage/evidence
```

Actual `.env` is untracked; placeholders above are not real credentials or validated thresholds. Setup after implementation: `python -m venv .venv`; activate on Windows (`.venv\Scripts\activate`), `pip install -r requirements.txt`, place verified model and export if needed, `uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1`. In `web/`, `npm ci` after lockfile exists, `npm run dev` for development or `npm run build` for local deployment. No code is claimed to already exist from this architecture alone. Add a scripted smoke test and demo replay clip with known labels so development can proceed if the phone is unavailable.

---

## 11. Security, fault tolerance and operational limits

Bind to localhost by default. Camera URL accepts only an approved local source configured by the operator; validate scheme, IP/device index, prohibit credentials in logs, redirects to unexpected hosts and arbitrary server-side URL fetching. A LAN camera may transmit unencrypted images; use trusted Wi-Fi, no port forwarding, avoid sensitive surroundings and stop phone streaming after use. Do not expose app to internet. If remote access is introduced later, implement authentication, authorization, TLS and a security review. Validate payload sizes, evidence IDs, path traversal, session transitions and upload MIME/content if upload is retained. Do not load untrusted `.pt` files (deserialization risks); use verified provenance and trusted model exports. Keep model/data licensing records and verify distribution rights before publishing code or weights.

| Fault | Recovery / UI behavior |
|---|---|
| Phone disconnect | Reconnect, invalidate results, show stale/unavailable |
| Model missing or corrupt | Fail readiness, disable START; do not substitute generic weights |
| CPU overload | Rate downshift, lower preview, explicit paused mode |
| Low memory | Stop additional workloads, reduce preview; report error if inference cannot continue |
| Bad quality | Skip model, show recapture instruction |
| Disk full / DB busy | Retry bounded writes; show unsaved evidence and persistence warning |
| Browser reconnect | Latest-state snapshot, no duplicate session creation |
| Worker exception | Log structured error, mark degraded/unavailable, safe restart or manual recovery |

---

## 12. Test plan and release gates

| Test type | Cases |
|---|---|
| Unit | Quality boundary values, ROI validity, coordinate inverse mapping, NMS contract, confidence clipping, missing calibration, three-frame matching, no-detection verdict, controller hysteresis and overload |
| Integration | Recorded video and phone acquisition, fresh frame IDs, reconnect/generation reset, correct annotation alignment, single model instance, clean shutdown, session persistence and pagination |
| API | Invalid settings/URLs, illegal transitions, stale evidence save, WebSocket reconnect, evidence path traversal, DB errors |
| UI | Offline/connecting/live/stale/review/paused states; keyboard navigation; responsive 1366×768; no fake metrics; raw vs detection switching |
| Performance | One vs two threads, 416 vs 640, headless vs UI, fixed vs adaptive CPU, 30-minute sustained run, slow clients |
| Research | Board-group split leakage, class harmonization, frozen test set, fixed seeds, raw result preservation and reproducible reports |

**Gate A — baseline:** checkpoint and taxonomy verified; historical reproduction completed or discrepancy documented. **Gate B — live MVP:** continuous fresh detections on real phone feed, no backlog, correct boxes, reconnect visible. **Gate C — compute:** measured normalized CPU budget with dashboard open; quality and actual FPS reported; degraded states tested. **Gate D — research:** independent domain evaluation, condition metrics, calibration/review analysis with no leakage. **Gate E — presentation:** session history, export and polished cockpit with authentic telemetry. Failure of a target triggers an explicitly documented change of profile or limitation, not substitution of simulated results.

---

## 13. Implementation roadmap (four-week planning target)

| Period | Deliverables | Exit criteria |
|---|---|---|
| Week 1 / Days 1–2 | Recover model and baseline; verify hardware; establish dataset register | Class mapping and model hash known |
| Week 1 / Days 3–6 | Phone stream, latest-frame mailbox, model runtime, basic exact-frame annotations | Genuine continuous detection; baseline CPU benchmark |
| Week 2 / Days 7–9 | Resource controller, ROI, quality, stale/reconnect state | Adaptive pacing and clear degraded state |
| Week 2 / Days 10–12 | SQLite, API, evidence, recorded test stream | Session persistence and live contracts stable |
| Week 3 / Days 13–15 | React shell, camera cockpit, controls, telemetry and design tokens | Complete live operator flow |
| Week 3 / Days 16–18 | History, evidence drawer, reports, research lab | Product UI complete with real data |
| Week 4 / Days 19–21 | Independent and mobile domain experiments, calibration, ablations | Reproducible CSVs and plots |
| Week 4 / Days 22–24 | Endurance, accessibility, UI performance, final report and demo | All achievable release gates documented |

Dataset collection/annotation can begin in parallel during weeks 1–2. If the checkpoint is missing or inadequate, obtaining/training a suitable nano checkpoint is a separate dependency that may extend the schedule. Prioritize Gate B before advanced UI or calibration. Keep 416 as the default only if measured small-defect recall is acceptable. The four-week plan is not a guarantee.

---

## 14. Final deliverables and scope lock

- A real phone-camera live inspection application with repeated fresh AI detection and exact-frame annotated results.
- A single lightweight verified PCB detector with a validated CPU deployment profile and adaptive resource controller.
- Quality guidance, review/referral, temporal consistency and optional validated confidence calibration.
- A polished, dark, camera-first Circuit Sentinal V2 control console with real telemetry, history and evidence review.
- Local session database, selected evidence, reproducible PDF/CSV/JSON reports.
- Research artifacts: model registry, dataset manifest, source/external/mobile results, calibration diagrams, ablations, CPU/FPS/latency plots and stated limitations.
- Setup guide, test suite, replay demo and final engineering report.

Explicit exclusions: mandatory new model training during development (unless checkpoint dependency fails), continuous tiled inference, multi-model ensembles, cloud services, ESP32-CAM, generic anomaly/open-set claims, large-scale manufacturing integration and expensive 3D frontend visuals. The project is designed for ordinary hardware; its actual throughput, small-defect accuracy, and research novelty remain to be validated. The exact user-requested spelling, Circuit Sentinal V2, is used throughout.

## 15. Source documents and research references

Primary source documents: `Live_PCB_Inspection_Project_Documentation.md` (26 Nov 2026), especially §§2–6 and 8–12; `Project-Proposal-1(1).pdf`, pp. 1–4; `PCB_Defect_Detection_Presentation (1)(1).pdf`, pp. 5–9, 12–15; `PCB_Defect_Detection_Research_Gap_Documentation (1)(1).pdf`, pp. 2–6 and its experimental methodology. The prior revised proposal in the conversation sets the 50% CPU target, mobile live feed, YOLOv8n/OpenVINO preference and removal of continuous tiling. The previous downloadable proposal file was not present in the current working directory; the visible proposal text and original sources were used instead.

References carried over from the supplied research-gap document (bibliographic details as reported there; not a new systematic literature review):

1. Zhou et al., “Review of Vision-Based Defect Detection Research and Its Perspectives for Printed Circuit Board,” Journal of Manufacturing Systems, 70, 557–578 (2023). DOI: 10.1016/j.jmsy.2023.08.019.
2. Bhattacharya and Cloutier, “End-to-End Deep Learning Framework for Printed Circuit Board Manufacturing Defect Classification,” Scientific Reports, 12, 12559 (2022). DOI: 10.1038/s41598-022-16302-3.
3. Lv et al., “A Dataset for Deep Learning Based Detection of Printed Circuit Board Surface Defect,” Scientific Data, 11, 811 (2024). DOI: 10.1038/s41597-024-03656-8.
4. Lee, “Few-Shot Adaptation of Foundation Vision Models for PCB Defect Inspection,” Journal of Imaging, 11(11), 415 (2025). DOI: 10.3390/jimaging11110415. Relevant background, not a required V2 technique.
5. Rashid et al., “PCB-Defect: An Annotated Dataset for Surface Defect Detection in Printed Circuit Boards,” Data in Brief, 64, 112296 (2026 issue). DOI: 10.1016/j.dib.2025.112296. Verify dataset version, license and class mapping before use.

**Architecture decision:** maximize practical live inspection within the available compute envelope, not model size; maximize visual clarity and instrument-like aesthetics, not browser rendering cost. Validate every performance and reliability claim experimentally.
