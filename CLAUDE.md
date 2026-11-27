# CLAUDE.md — Circuit Sentinal V2 Operational Manual

This file is the permanent operational instruction manual for every Claude Code session working on this project. Read it completely before implementing any phase.

---

## 1. Project Identity and Objective

**Circuit Sentinal V2** is a CPU-budgeted, reliability-aware live PCB surface-defect inspection research demonstrator. A smartphone streams MJPEG video over a local Wi-Fi network to a Windows laptop. A PCB-trained YOLOv8 detector (OpenVINO CPU) continuously inspects fresh frames for six bare-board defect classes. An adaptive resource controller keeps total machine CPU near or below 50%. FastAPI exposes results and telemetry; SQLite persists evidence; a React frontend provides a cinematic industrial inspection cockpit.

The scientific contribution is measuring the reliability–latency–compute trade-off under imaging variation and competing CPU load — not inventing a new neural-network architecture.

---

## 2. Permanent Engineering Contracts and Precedence

| Priority | Document | Role |
|----------|----------|------|
| PRIMARY (authoritative) | `Circuit_Sentinal_V2_Architecture.md` | Architecture, components, stack, constraints, data flow, API contracts, DB schema, frontend design, research methodology, test criteria |
| SECONDARY (supplementary) | `Revised_Live_PCB_Inspection_Proposal.md` | Research objectives, project goals, implementation methodology, operational constraints |

**When the two documents conflict, the primary architecture document wins.**

**Before implementing any phase:** Read CLAUDE.md → Read both engineering contracts → Read `docs/IMPLEMENTATION_STATUS.md` → Read `docs/DECISIONS.md` → Inspect existing source code → Identify dependencies.

Do not modify, delete, rename, replace or silently reinterpret either source document.

---

## 3. Mandatory Context-Reading Instructions

Every new Claude Code session MUST:
1. Read `CLAUDE.md` completely.
2. Read `Circuit_Sentinal_V2_Architecture.md` completely.
3. Read `Revised_Live_PCB_Inspection_Proposal.md` completely.
4. Read `docs/IMPLEMENTATION_STATUS.md`.
5. Read `docs/DECISIONS.md`.
6. Only then begin any implementation work.

---

## 4. Core System Architecture

**Modular monolith** — one Python process, one Uvicorn worker, one SQLite database, one camera source, one loaded model.

```
Smartphone MJPEG → Capture thread (latest-frame mailbox)
                 → Raw preview encoder → FastAPI MJPEG
                 → Adaptive scheduler → Quality gate → YOLO/OpenVINO
                                                     → Temporal consistency → Decision policy
                                                                            → Annotated result mailbox → FastAPI MJPEG + WebSocket
                                                                            → Bounded writer → SQLite + JPEG evidence
CPU/RAM monitor → Adaptive scheduler
FastAPI → React frontend (localhost)
```

**Key modules:** `config.py`, `camera.py`, `quality.py`, `detector.py`, `scheduler.py`, `reliability.py`, `inspection.py`, `database.py`, `api.py`, `main.py`

---

## 5. Approved Technology Stack

| Layer | Technology |
|-------|-----------|
| Language | Python 3.10/3.11 |
| Model runtime | OpenVINO FP32 CPU (preferred); PyTorch CPU (dev fallback) |
| Image processing | OpenCV (headless), NumPy |
| Acquisition | OpenCV VideoCapture |
| Resource monitoring | psutil |
| Backend | FastAPI, single Uvicorn worker |
| Persistence | SQLite WAL mode |
| Frontend | React + TypeScript + Vite + CSS/Tailwind |
| Charts | Lightweight SVG/Canvas only |
| Evaluation | NumPy, SciPy, scikit-learn, Matplotlib |
| PDF export | jsPDF or browser print-to-PDF |

**Prohibited:** CUDA/GPU, Redis, message brokers, cloud services, additional neural networks, Kubernetes, microservices, WebGL shaders, heavy animation libraries, 3D rendering.

---

## 6. Engineering Philosophy

- **Simplicity over sophistication.** Working functionality over theoretical architectural perfection.
- **Minimal dependencies.** Every dependency must have a clear practical purpose.
- **Readable code.** No clever abstractions that obscure intent.
- **Verified results.** Never fabricate detections, telemetry, or research results.
- **Computational efficiency.** CPU-first; no mandatory GPU.
- **Genuine implementation.** No mock/simulated functionality in production paths.
- **Visual excellence through layout and typography,** not rendering overhead.

---

## 7. Computational and Hardware Constraints

| Constraint | Value |
|-----------|-------|
| CPU target | ≤50% total system; aim 40–45% operating band |
| Application CPU | ≤35–40% headroom |
| RAM | ≤4 GB combined application footprint |
| Loaded models | Exactly one at a time |
| In-flight inferences | Exactly one at a time |
| Camera sources | Exactly one active at a time |
| Frame buffer | Single-slot mailbox (overwrite, no FIFO) |
| Uvicorn workers | Exactly one (never duplicate) |
| Preview FPS | 10–15 FPS target; reduce under load |
| Inference FPS | 5–8 FPS target; 3 FPS minimum; adaptive |
| p95 PC receipt-to-result | Target ≤500 ms |
| Stale frame timeout | ~2 seconds (configurable) |

Treat numerical targets as engineering goals requiring actual measurement, not guarantees.

---

## 8. Code Quality and Simplicity Rules

- No comments explaining what code does — only why (non-obvious constraints, workarounds, invariants).
- No docstrings beyond a single short line.
- No backward-compatibility shims for removed features.
- No error handling for impossible scenarios — only boundary validation.
- No feature flags or premature abstractions.
- Three similar lines is better than a premature abstraction.
- Prefer editing existing files to creating new ones.
- No security vulnerabilities (command injection, path traversal, XSS, SQL injection).

---

## 9. Camera and Inference Invariants

- Every annotated JPEG corresponds exactly to the frame on which inference ran.
- Never display stale boxes over new moving frames.
- Never process the same frame twice.
- Never queue unbounded frames — single-slot mailbox only.
- Clear temporal history on: source disconnect, reconnect, changed ROI, new board, scene change.
- Use a new source/session generation ID on reconnect; discard results from old generation.
- Mark feed stale if no decoded frame arrives for ~2 seconds.
- Never fabricate detections or show synthetic results as real.

---

## 10. Reliability and Inspection Decision Rules

**Decision states (mutually exclusive, precedence order):**
1. `UNAVAILABLE` — no fresh frame, stopped/paused
2. `RECAPTURE_REQUIRED` — quality or framing fails
3. `DEFECT_FOUND` — confirmed candidate meets validation-derived threshold
4. `REVIEW_REQUIRED` — ambiguous/provisional evidence
5. `NO_DEFECT_OBSERVED` — quality valid, no candidate under defined policy

**Critical rules:**
- `NO_DEFECT_OBSERVED` ≠ certified defect-free board — never imply certification.
- Never automatically accept or certify a board.
- Distinguish raw camera health from inference health.
- Distinguish frame/zone verdict from session outcome.
- Low-quality rejections stay in coverage denominators; never silently exclude them.
- Operator disposition is stored independently with timestamp.

**Temporal consistency:** last 3 successful inference frames; candidate confirmed if matched in ≥2 of 3; expire after ~1.5 seconds or scene change.

---

## 11. Frontend Visual Identity

**Theme:** Dark-only cinematic industrial machine-vision workstation. NOT a generic SaaS dashboard.

**Design tokens (use exactly):**
```css
--void: #090A0B; --canvas: #101214; --panel: #15181B; --panel-raised: #1B1E21;
--line: #30343A; --text: #F2F3F4; --muted: #A0A6AD;
--accent: #E85B35; --defect: #FF5B60; --review: #F4B85C;
--healthy: #61D6A0; --offline: #9CA3AF; --radius: 8px; --space: 8px;
--font-ui: 'Inter'; --font-display: 'Space Grotesk'; --font-mono: 'IBM Plex Mono';
```

**Prohibited visual approaches:** blue-purple gradients, excessive glassmorphism, WebGL, 3D scene, particle animation, continuously running shaders, decorative autoplay video, fake technical readouts.

**Color semantics:** Red = defect/error only. Amber = uncertainty. Green = healthy connection/valid input (NOT board pass). Always pair status colors with text labels and icons.

**Layout:** Camera viewport = 65–72% content width. Right inspector panel = 300–360px. Navigation rail = 64px. Bottom telemetry band = 100–145px. Must work at 1366×768 without scrolling on live view.

---

## 12. Research Integrity and Data Provenance Rules

- Never fabricate experimental results, metrics, or telemetry.
- Never substitute generic COCO-trained weights for PCB-trained detector.
- All model artifacts must have recorded SHA-256 hashes.
- Calibration artifacts must identify: checkpoint, runtime, input size, NMS settings, class mapping, domain.
- Dataset splits must separate by board/layout/source identity BEFORE generating recaptures.
- No adjacent-frame leakage between train/validation/test.
- Report unmatched classes and excluded images explicitly.
- `NO_DEFECT_OBSERVED` ≠ false acceptance rate unless a validated acceptance policy exists.
- If results fail hypotheses, report them honestly.
- Research Lab UI shows "Not evaluated" instead of synthetic metrics.

---

## 13. Testing and Verification Requirements

**Gate A — Baseline:** checkpoint + taxonomy verified; historical reproduction completed.
**Gate B — Live MVP:** continuous fresh detections on real phone feed, correct boxes, reconnect visible.
**Gate C — Compute:** measured CPU budget with dashboard open; degraded states tested.
**Gate D — Research:** independent domain evaluation, calibration/review analysis, no leakage.
**Gate E — Presentation:** history, export, polished cockpit with authentic telemetry.

Never claim phase completion based solely on code generation. Run relevant tests, verify acceptance criteria, then stop and report.

---

## 14. Development Phases and Execution Discipline

| Phase | Focus |
|-------|-------|
| 0 | Context establishment (COMPLETE) |
| 1 | Foundation, environment setup, model validation |
| 2 | Continuous live camera and inference pipeline |
| 3 | Adaptive CPU resource controller |
| 4 | Optical quality and inspection reliability engine |
| 5 | Inspection sessions, SQLite, evidence management |
| 6 | FastAPI backend and real-time streaming |
| 7 | Cinematic frontend and live inspection cockpit |
| 8 | History, reports, research laboratory, system console |
| 9 | Research experiments and scientific evaluation |
| 10 | System hardening, testing, documentation, final release |

**Do not independently advance to subsequent phases.** Each phase requires an explicit prompt.

---

## 15. Prohibited Technologies and Unnecessary Complexity

NEVER introduce:
- CUDA / mandatory GPU
- Redis or any message broker
- Cloud services of any kind
- Kubernetes or container orchestration
- Multiple neural networks (one PCB detector only)
- Microservices (modular monolith only)
- Multiple Uvicorn workers
- Unbounded queues
- WebGL shaders or 3D rendering
- Heavy animation libraries (GSAP, Three.js, etc.)
- Generic COCO-trained weights
- Mandatory model training on the laptop

---

## 16. Phase Completion Protocol

**Before implementation:** Read CLAUDE.md → Read both contracts → Read IMPLEMENTATION_STATUS.md → Read DECISIONS.md → Read phase requirements → Inspect existing code.

**During implementation:** Implement actual working functionality. Keep minimal. Preserve existing. Handle realistic failure conditions. Execute commands and tests. Debug errors.

**After implementation:** Run regression tests → Verify acceptance criteria → Update IMPLEMENTATION_STATUS.md → Record decisions in DECISIONS.md → Document blockers honestly → Report actual test results → **Stop before next phase.**

---

## 17. Context Recovery and Architectural Consistency Rules

After any context reset, compaction, or new session:
1. This CLAUDE.md is your authoritative operational guide.
2. Re-read both engineering contracts before any implementation.
3. Check IMPLEMENTATION_STATUS.md for current phase and blockers.
4. Check DECISIONS.md for recorded engineering choices.
5. Inspect existing source code before writing new code.
6. Never assume a module, model, or dataset exists unless physically present in the repository.
7. Numerical performance figures in engineering contracts are targets requiring measurement — not guarantees.
