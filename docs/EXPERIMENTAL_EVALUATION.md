# Experimental Evaluation — Circuit Sentinal V2

**Date:** 2026-11-27  
**Phase:** 9 — Minimal Experimental Validation and Computational Performance Evaluation  
**Status:** PRELIMINARY MVP EVALUATION COMPLETE

---

## 1. Evaluation Objective

Verify that the complete Circuit Sentinal V2 application functions correctly and measures its computational efficiency. This is a practical MVP evaluation, not an exhaustive scientific evaluation. Full accuracy evaluation (Gate D) requires a labelled PCB dataset not currently available.

---

## 2. Hardware and Environment

| Component | Value |
|-----------|-------|
| Machine | Lenovo IdeaPad 5 15ITL05 |
| CPU | Intel Core i5-1135G7 (4 cores / 8 threads, up to 2419 MHz, Tiger Lake) |
| RAM | 16 GB (available at measurement: ~1–2 GB due to background processes) |
| OS | Windows 11 10.0.26200 |
| Python | 3.14.7 |
| OpenVINO | 2026.4.1 |
| Ultralytics | 8.4.220 |
| PyTorch | 2.15.0+cpu |
| OpenCV | 5.1.0 |
| psutil | 7.2.2 |
| Node / npm | Frontend build only |
| React / Vite | React 19 + TypeScript + Vite 8.4 |

Baseline system CPU at idle: ~22–31%. This machine runs several background processes (Windows services, Teams, etc.) that contribute to baseline.

---

## 3. Model and Runtime Profile

| Property | Value |
|----------|-------|
| Checkpoint | `models/best.pt` |
| Checkpoint SHA-256 | `4cd8dba8c49c24d3661b7b2ffde0ea30c050a79a7be42a29da4284bc4cf5952a` |
| Architecture | YOLOv8n |
| Parameters | 3,012,018 |
| Classes | open_circuit, short, mouse_bite, spur, spurious_copper, missing_hole |
| Export | `models/best_openvino_model` |
| Export XML SHA-256 | `231367901cc0cac63297b861eeaaee7b0386b4787eefa2098995879410ec5f79` |
| Runtime | OpenVINO FP32 CPU |
| Input size | 416 × 416 px |
| Inference threads | 2 |
| Candidate confidence | 0.05 (all candidates forwarded; temporal filter and 0.25 reporting threshold applied above) |

**Note:** This checkpoint was PCB-trained on the original CircuitSentinel project. Accuracy on external PCB test sets is NOT verified — no ground-truth annotations were available during Phase 9. See E2.

---

## 4. Experimental Methodology

All experiments use the existing frozen model and application components without retraining, fine-tuning, or modification of the detection algorithm.

Short measurement durations (30–60 seconds per configuration) are used for the MVP evaluation and are explicitly labelled PRELIMINARY. The full protocol calls for 30-minute endurance tests (Gate E, Phase 10).

Camera source for live tests: laptop integrated webcam (device 0). Smartphone MJPEG stream remains physically unverified.

Synthetic frames (480×640 random BGR arrays) used for deterministic latency measurements where camera is not required.

---

## 5. Experiment Status: E1–E9

| ID | Name | Status | Source |
|----|------|--------|--------|
| E1 | Model and OpenVINO Verification | COMPLETED | results/model_benchmark.json |
| E2 | Cross-Dataset Evaluation | DEFERRED — no annotated dataset | — |
| E3 | Optical Quality Verification | PRELIMINARY — synthetic conditions | results/phase9_qual_temp.json |
| E4 | Resolution and ROI Comparison | PRELIMINARY — Phase 1 data reused | results/model_benchmark.json |
| E5 | Confidence Calibration | DEFERRED — no calibration data | — |
| E6 | Temporal Consistency | COMPLETED (functional) | results/phase9_qual_temp.json |
| E7 | Fixed vs Adaptive Scheduling | COMPLETED (preliminary) | results/adaptive_scheduler_benchmark.json |
| E8 | Quality Gate vs Disabled | COMPLETED (synthetic) | results/phase9_qual_temp.json |
| E9 | Complete Application Performance | PARTIAL — Config A/B done | results/live_mvp_benchmark.json + live |

---

## 6. Genuine Measurements

### E1 — Model Verification

| Profile | Runtime | Input | Mean ms | p95 ms | Load ms |
|---------|---------|-------|---------|--------|---------|
| A | PyTorch | 640px | 86.5 | 132.7 | 3517 |
| **B (deployed)** | **OpenVINO** | **416px** | **40.5** | **80.1** | **1633** |
| C | OpenVINO | 320px | 41.9 | 61.4 | 688 |
| D | OpenVINO | 640px | 34.6 | 61.6 | 660 |

Deployed profile (B) chosen for defect-recall balance. These are unrestricted throughput figures; operating latency at 3–5 FPS target is 28–38 ms mean.

Checkpoint and OpenVINO SHA-256 hashes verified. Class mapping correct (6 PCB defect classes).

### E3 — Quality Gate Latency (Synthetic)

| Condition | Mean ms | p95 ms | Is Acceptable | Flag |
|-----------|---------|--------|---------------|------|
| Normal (brightness 130, blur 1752) | 1.251 | 1.729 | ✓ | — |
| Dark (brightness 9.5) | 0.813 | 0.898 | ✗ | TOO_DARK |
| Uniform (blur 0.0) | 0.827 | 1.050 | ✗ | BLURRY |

Quality gate target: <5 ms per frame. All measurements well within target.

### E6 — Temporal Consistency Latency + Behavioral Verification

| Condition | Mean ms | p95 ms |
|-----------|---------|--------|
| No detections (empty frame) | 0.238 | 0.324 |
| With detections (1 candidate) | 0.243 | 0.328 |

Target: <2 ms. Actual: <0.35 ms. ✓

Behavioral verification (deterministic):

| Check | Result |
|-------|--------|
| Single observation → NOT confirmed | ✓ |
| Two consecutive → confirmed | ✓ |
| Reset clears history | ✓ |
| Unit test suite (41 tests) | PASS |

### E7 — Fixed vs Adaptive Scheduling (Headless, Webcam, 50s)

| Config | Mode | FPS | Sys CPU mean | App CPU | Latency mean | Over 50% |
|--------|------|-----|-------------|---------|--------------|---------|
| A — Fixed 3 FPS | Fixed | 3.0 | 24% | 3.5% | 28 ms | 4% |
| B — Fixed 5 FPS | Fixed | 5.0 | 38% | 7.0% | 38 ms | 12% |
| C — Adaptive 3–5 FPS | Adaptive | 3.0→5.0 | 25% | 5.5% | 30 ms | 0% |
| D — Adaptive + load | Adaptive | 0.0 (paused) | 53% | 12.5% | — | 68% |

All configurations within 50% CPU target except D (overload load test, as designed). Adaptive mode (C) outperformed fixed 5 FPS on CPU headroom. Test D confirmed overload detection and inference suspension. Camera continued streaming throughout.

### E8 — Quality Gate Overhead

Quality assessment adds ~1.0–1.3 ms per frame on average (target: <5 ms). Temporal tracker adds ~0.24 ms. Combined overhead well within the 7 ms per-frame budget.

Rejected frames avoid one ~40 ms inference call each — quality gate provides computational savings when frames are inadequate.

### E9 — Complete Application Performance

**Config A — Headless pipeline at 3 FPS (from live_mvp_benchmark.json):**

| Metric | Value |
|--------|-------|
| Sys CPU mean | 24% |
| App CPU | 5% |
| RSS | 625 MB |
| Inference latency mean | 32 ms |
| Capture FPS | 9.9 |
| Within 50% budget | ✓ |

**Config B — FastAPI backend idle (model loaded, no inference, 2026-11-27):**

| Metric | Value |
|--------|-------|
| Backend RSS | 471 MB |
| Backend CPU idle | 0.8% |
| Sys CPU | 22.7% |

**Config C — With React frontend:** Browser CPU measurement unavailable (unreliable from automated tooling). Frontend build: 325.89 kB JS (clean), TypeScript 0 errors.

**Config D — With evidence persistence:** DB init 11.57 ms, evidence write 4.03 ms/save, inference path blocked 0 ms (async queue).

---

## 7. Computational Efficiency Findings

No redundant model instances, camera workers, inference workers, or WebSocket connections were found during the Phase 9 audit. The existing application architecture is correct:

- One Python process, one Uvicorn worker ✓
- One model instance loaded at startup ✓
- One camera source at a time ✓
- Single-slot latest-frame mailbox ✓
- Bounded evidence queue ✓
- Background writer owns sole write connection ✓
- WebSocket broadcasts coalesced at ~1 Hz ✓

**Minor observations (no action required):**
- System baseline CPU (22–31%) reflects background Windows processes, not application overhead
- Memory available (~1 GB during tests) is tighter than ideal; application uses ~471–625 MB RSS
- No memory leaks observed during 50s tests

---

## 8. Functional Verification Findings

**Backend integration verified:**
- `GET /health` → model_ok, db_ok, correct SHA-256
- `GET /status/live` → UNAVAILABLE (no camera, correct)
- `GET /sessions` → returns previous sessions
- `GET /system/storage` → DB size, evidence count
- `GET /research/runs` → 8 result files returned
- `PATCH /system/settings` → runtime-safe config updates

**Frontend build verified:**
- TypeScript: 0 errors
- Production build: 325.89 kB JS, 953 ms build time
- Routes: /live, /history, /history/:id, /lab, /system

**E2E browser workflow status:**
- Camera-to-report full workflow NOT verified (requires live camera + browser interaction)
- Phase 7 frontend was verified live in browser during Phase 7/8 development
- Session history retrieval: verified (5 sessions accessible via API)

**Bugs found during Phase 9:** None. The IB-001 (WebSocket proxy) and backend WS get_runtime() fixes from Phase 8 remain in effect.

---

## 9. Known Limitations

| Limitation | Impact |
|-----------|--------|
| No PCB ground-truth annotations | Cannot report mAP, precision, recall, F1 — E2 deferred |
| Smartphone MJPEG unverified | Live demo flow requires physical device test |
| Browser CPU unavailable | Total application CPU cannot include browser contribution |
| Confidence calibration deferred | Raw confidence scores used; reliability not formally calibrated |
| Camera-to-report E2E not browser-verified | Requires live camera session in running app |
| 30-minute endurance test deferred | Required for Gate E (Phase 10) |
| Glare/reflection quality conditions not tested | Requires physical camera setup with controlled lighting |

---

## 10. Deferred Scientific Evaluation

| Item | Reason Deferred |
|------|----------------|
| E2: Cross-dataset mAP | No compatible annotated PCB evaluation dataset available |
| E5: Confidence calibration | No labelled calibration data; no held-out evaluation split |
| E9-C/D full browser measurement | Browser CPU not reliably attributable via psutil |
| 30-minute endurance test | Phase 10 — requires unattended sustained operation |
| Smartphone MJPEG full test | Physical device required; not available during Phase 9 |

---

## 11. Recommended MVP Operating Configuration

```
Model:           YOLOv8n OpenVINO FP32 CPU @ 416px
Scheduling:      Adaptive, initial 3 FPS, max 5 FPS
CPU target:      ≤50% system
Quality gate:    Enabled (brightness, blur, glare, framing checks)
ROI:             Normalized 0.15/0.15 → 0.85/0.85 (centered 70×70%)
Temporal:        3-frame window, 2-of-3 confirmation
Reporting conf:  0.25
Preview FPS:     10 (target)
Telemetry:       ~1 Hz
Backend:         Single Uvicorn worker, localhost:8000
Frontend:        Production build (325.89 kB) or Vite dev server
Camera:          Smartphone MJPEG preferred; webcam supported
```

This configuration keeps system CPU at 24–38% under normal operation, well within the 50% target.

---

## 12. Phase 10 Readiness

The application is ready for Phase 10 final hardening with the following conditions:

**Complete:**
- Modular monolith architecture ✓
- OpenVINO PCB detector with verified provenance ✓
- Adaptive CPU scheduling with overload protection ✓
- Optical quality gate ✓
- Temporal consistency (2-of-3 confirmation) ✓
- Inspection session lifecycle ✓
- SQLite evidence persistence ✓
- FastAPI backend with MJPEG + WebSocket ✓
- Complete React frontend (all 5 routes) ✓
- 215/215 backend tests passing ✓
- TypeScript 0 errors, clean production build ✓
- Research Lab showing genuine measurements ✓

**Pending for Phase 10:**
- Smartphone MJPEG physical verification
- 30-minute endurance test
- Full E2E browser workflow verification
- Dataset availability for Gate D (may remain blocked)
- Security review (localhost binding, path traversal, payload validation)
- Demo replay clip creation
- Final README and setup guide update

The MVP core is functional and computationally verified.
