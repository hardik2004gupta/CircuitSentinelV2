# CPU-Efficient, Reliability-Aware Live PCB Defect Detection Using Mobile Camera and Lightweight Deep Learning

**Revised project proposal | Version 2.0 | 26 November 2026**

**Project type:** B.Tech major project and applied research prototype  
**Primary requirement:** Continuous live-feed defect localization  
**Deployment:** Single Windows laptop, CPU-only, local Wi-Fi  
**Planned duration:** Four weeks, conditional on checkpoint and data availability

## 1. Abstract

Printed circuit board (PCB) surface defects can cause electrical faults and reduced product reliability. Benchmark-trained detectors may perform well on standardized images while failing under mobile-camera imaging variations, especially blur, glare, poor illumination and insufficient spatial detail. This project extends the existing YOLOv8/DeepPCB/FastAPI/React inspection demonstrator into a continuous live inspection system using a smartphone as a camera and an ordinary laptop as the inference server. A PCB-trained lightweight detector, preferably YOLOv8n, is deployed through a CPU-optimized runtime with a bounded, adaptive detection cadence. A fixed PCB region of interest, simple image-quality measurements, optional validation-fitted confidence calibration and short-window temporal consistency support an operator-facing decision policy. Fresh bounding boxes are rendered on their corresponding video frames, with unreliable images explicitly referred for recapture or manual review. The research evaluates the trade-off between detection reliability, fresh detection rate and CPU usage under controlled imaging changes and an independent physical-defect image dataset. The goal is a practical, low-cost live prototype, not a certified industrial acceptance system. No additional neural-network training is required if a suitable existing PCB-trained checkpoint is available.

## 2. Problem statement and objectives

The existing project documents an image-upload workflow and six defect categories. Its presentation reports mAP@0.5 = 98.6%, best F1 = 0.96 and optimal confidence threshold = 0.489. These figures are unverified baseline claims, not live-camera performance. The exact model variant, checkpoint and data split must be recovered.

The objective is to answer: **Can a lightweight PCB detector provide continuous, useful live defect localization while maintaining an approximately half-capacity CPU budget, and can simple reliability-aware controls reduce misleading inspection outcomes under poor imaging conditions?**

1. Capture continuous video from a smartphone over a local network.
2. Automatically detect and localize supported PCB defects repeatedly on fresh video frames, without an upload or capture button.
3. Keep the live pipeline responsive by bounding CPU usage, avoiding frame backlogs and adapting detection cadence.
4. Identify poor capture quality and guide the operator toward better images.
5. Evaluate detection quality, temporal consistency, missed defects, review burden and computational efficiency.
6. Retain the existing dashboard and add a minimal inspection history.

## 3. Scope

### 3.1 Supported bare-board surface defects

| Class | Meaning |
|---|---|
| Open circuit | Visible break in a conductive trace |
| Short circuit | Unintended visible connection between conductors |
| Mouse bite | Irregular missing copper at an edge |
| Spur | Unintended copper projection |
| Spurious copper | Unwanted isolated copper region |
| Missing hole | Absent expected hole |

Scope is visually observable defects represented by the training data. It does not include assembled component placement, polarity, solder-joint faults, hidden electrical failures, or unknown-defect recognition. A visual detection does not establish electrical continuity.

## 4. Target hardware and resource budget

| Item | Design assumption / target |
|---|---|
| Laptop | Lenovo IdeaPad 5 15ITL05, MTM 82FG01B5IN |
| CPU | Intel Core i5-1135G7, 4 cores / 8 logical processors |
| RAM | 16 GB DDR4 |
| GPU | Intel Iris Xe integrated; not required for inference |
| Storage | 512 GB NVMe SSD |
| Camera | Existing smartphone, fixed stand or stable handheld positioning |
| Network | Local Wi-Fi; no cloud |
| CPU budget | Whole-device average <=50% during normal live operation on an otherwise lightly loaded laptop; project CPU target <=35–40% to leave headroom |
| Memory budget | Project processes + dashboard target <=4 GB resident memory (avoid double-counting shared memory where measurable) |
| Preview | 720p capture at approximately 15 FPS, adjustable to 10 FPS |
| Detection | 5 FPS initial cap, test 5–8 FPS; 3 FPS minimum useful fallback for stationary demonstration |
| Model input | 416 pixels initially; evaluate 320 and 640 on held-out validation data |
| Inference threads | 2 initially; one inference stream; batch size 1 |
| Freshness | Target p95 PC receipt-to-result <=500 ms; mark result stale after 1 s (initial settings) |

These are engineering targets, not benchmark results or guarantees. CPU utilization is a proxy for half-capacity, not a direct measure of maximum FLOPS, electrical power or physical cores. OS activity, thermal throttling, camera decoding, browser rendering and model choice affect the budget. Confirm actual hardware and baseline idle load before tests. If the machine cannot meet 3 fresh detection FPS without violating the CPU or detection-quality constraints, report the limitation rather than claiming success.

## 5. Model and runtime

Preferred detector: PCB-trained YOLOv8n (approximately 3.2M parameters for standard detection configuration; exact parameter count depends on the checkpoint). Prefer OpenVINO FP32 CPU inference, single stream and two inference threads; ONNX Runtime CPU with limited threads is a fallback. Start by confirming the existing best.pt variant, class order, checkpoint hash, input conventions and preprocessing. A smaller architecture cannot be created merely by renaming a larger checkpoint or exporting it. If existing weights meet quality and compute requirements, retain them. Otherwise acquire a compatible PCB-trained nano checkpoint with documented provenance, or arrange a one-time training run on suitable hardware; no mandatory training on the laptop. A generic COCO detector is not a PCB detector.

Use a single fixed input shape per export; create separate exports if switching between 320/416/640. Choose the final resolution by validation recall, especially small-defect recall, and sustained CPU performance. Lowering resolution can destroy important fine detail. Prefer cropping a tightly framed PCB ROI and reducing FPS before sacrificing necessary resolution. INT8 post-training quantization is optional only after FP32 evaluation, representative calibration data and measured accuracy comparison; no mandatory quantization.

## 6. System architecture

```text
Smartphone IP-camera app (720p MJPEG over LAN)
              |
       OpenCV capture worker
     latest-frame slot + frame ID
        /                 \
 Raw live preview       Inference worker (rate-limited)
 (10–15 FPS)                 |
                         Fixed PCB ROI
                              |
                      Image quality checks
                              |
                  PCB-trained YOLOv8n / OpenVINO
                              |
                     Confidence + 3-frame evidence
                              |
                    Operator-facing decision state
                              |
                   Annotated matching frame + metadata
                              |
                      FastAPI / React dashboard
                              |
                    SQLite inspection/event history

CPU monitor -> adjusts inference cadence and preview rate
```

The phone only acquires video; the laptop runs all detection. Use an MJPEG-compatible phone app; verify stream endpoint with OpenCV. Keep the service local and do not expose the camera or API to the internet.

## 7. Implementation methodology

### 7.1 Continuous acquisition and fresh-frame scheduling

A single capture worker reads the network stream, attaches monotonically increasing frame IDs and PC receipt timestamps, then replaces a one-element latest-frame buffer. A single inference worker reads the newest not-yet-processed frame at the allowed cadence. Do not queue old frames, process the same frame twice, or mutate the shared raw frame. Use a lock or atomic swap to publish frame metadata. Reconnect with bounded retries and show disconnected/stale states. A new board or camera repositioning clears temporal evidence.

The raw preview and annotated results may appear in separate panels, with raw preview at ~15 FPS and actual AI results at ~5 FPS. Every annotated JPEG must correspond to the exact frame on which inference ran. Do not overlay old boxes on new moving frames or represent repeated display frames as new predictions. Display frame age, live detection FPS and connection status. Encode each output once; throttle browser polling and avoid busy loops.

### 7.2 Resource-aware detection scheduling (primary systems contribution)

Monitor total system CPU and normalized application-process CPU (including backend and browser overhead where attributable) using psutil and OS counters. For a process returning CPU percentages on a per-logical-CPU scale, divide by logical processor count. Sample every second, use a rolling 5-second average and log actual throughput. Start with 5 fresh inferences/s and two inference threads. Reduce rate by one inference/s when system average exceeds 50% or app average exceeds 40%; recover slowly when system is below 40% and app below 30% for a sustained interval (e.g., 10 s), to a maximum of 8/s. Use a monotonic next-start deadline and only one in-flight inference. At 3 FPS, reduce preview rate first; if still overloaded, pause new inference with an explicit OVERLOAD status or select a separately validated lighter profile. Never silently report stale results as live. If background work alone exceeds 50%, the application cannot guarantee the system cap. Record these events.

```text
capture loop: replace latest_frame with fresh frame and ID
inference loop:
    wait until next allowed start; take newest unprocessed frame
    if stream stale: invalidate result and clear temporal state
    else crop ROI; check capture quality
    if quality invalid: publish RECAPTURE; skip inference; reset evidence
    else: infer once; update evidence; publish matching annotated frame
monitor loop: adjust allowed inference rate using rolling CPU averages
```

### 7.3 Region of interest and quality gate

Show a fixed rectangular PCB alignment guide. Crop inside this guide and keep aspect ratio when resizing/padding. For a stationary board, this is sufficient and avoids an extra segmentation network. Inspect brightness, variance of Laplacian (blur), bright-pixel proportion (glare proxy) and basic framing. Tune these thresholds on validation captures; glare and blur checks are heuristics, not validated defect detectors. Poor-quality frames still appear in the live preview but trigger a recapture instruction rather than an unreliable defect decision. Board presence and coverage are operator-assisted; do not infer board completeness from a defect-only model. Inspect different board regions sequentially if a whole-board view lacks detail.

### 7.4 Detection and confidence

Use a low candidate score floor initially (e.g., 0.05–0.10, tuned on validation data) and a separate reporting/review threshold. The original 0.489 value is only a baseline operating point for the original checkpoint. Standard AP evaluation uses the appropriate low validation score floor, not the live acceptance threshold. If validation detections are sufficient, fit a single scalar temperature to post-NMS confidence scores using one-to-one ground-truth matching (correct class and IoU >=0.5); report ECE with 15 bins and Brier score on held-out data. This calibration measures confidence in retained detection correctness, not probability of a defect-free board. If calibration is unsupported by sample size or not beneficial, retain raw scores and disclose it.

### 7.5 Short-window temporal evidence

Keep the last three distinct valid inference frames only. For a stationary, aligned PCB, associate candidates using class and IoU (e.g., 0.3–0.5, validation tuned). A candidate appearing in at least two of three frames may be shown as temporally confirmed. Display provisional candidates immediately; a one-frame candidate must not silently vanish from the inspection record or be mistaken for clearance. Reset evidence on quality failure, board replacement, stream outage or significant camera movement. Compare single-frame and temporal policies experimentally; systematic misses are not fixed by temporal voting. Do not use tracking to fabricate predictions between inference frames.

### 7.6 Inspection decisions

| Status | Meaning |
|---|---|
| DEFECT FOUND | Candidate satisfies validated reporting/consistency policy |
| REVIEW REQUIRED | Uncertain candidate or conflicting observations; operator checks |
| NO DEFECT OBSERVED | No detected candidates in inspected ROI; not a certified pass |
| RECAPTURE REQUIRED | Capture quality or framing insufficient |
| STREAM OFFLINE / OVERLOAD | No valid fresh inference available |

The system never automatically certifies a board as defect-free. The operator can save a board-level result, add notes and record human findings. A snapshot button is optional for saving evidence, never required for triggering detection. In research, measure how often defective boards receive NO DEFECT OBSERVED as a false-clear proxy, including missed detections, separately from actual operator-approved acceptance.

## 8. Dataset and research plan

| Domain | Purpose |
|---|---|
| DeepPCB | Reproduce source baseline and compare candidate input sizes; recover original grouped split |
| PCB-Defect V1 | Independent images of physically fabricated defects; verify class definitions and freeze version |
| PHONE-PCB | Mobile-camera capture and robustness study; separate printed recapture from genuine physical samples |

PCB-Defect V1 has 230 images and 1,704 annotations according to the supporting research document; its images are scanner-acquired, not mobile-camera images. Evaluate only harmonized categories and document excluded labels; unmatched classes must not silently count as negatives. Printed PCB samples are useful for repeatable camera tests but cannot establish physical-defect detection. Genuine physical boards with known ground truth are needed for direct physical live validation. If they are unavailable, explicitly report this limitation and demonstrate on prints plus independent dataset evaluation.

Start with 15–20 distinct board layouts/specimens, including known defective and clean samples where possible. Collect short clips under normal lighting, low light, glare, motion/focus blur, close distance and far distance (roughly 90–120 clips). Sample 3–5 distinct frames per clip for annotation as resources permit; retain the clips for temporal tests. Record camera model, resolution, distance, lighting, board ID, source image ID and acquisition type. Label only visible ground-truth defects, and document visibility/coverage. Split by board/layout/source identity BEFORE generating recaptures or crops. Validation and test boards must be independent; no adjacent-frame leakage. Do not count hundreds of frames from the same board as hundreds of independent boards.

## 9. Research questions and gap coverage

- RQ1: How do camera conditions and independent domains change defect recall and false-negative rate for a frozen source-trained detector?
- RQ2: Does quality-aware selective referral and short-window temporal evidence reduce misleading no-defect outcomes at comparable inspection coverage?
- RQ3: Can adaptive detection cadence maintain a CPU utilization budget while preserving fresh inference throughput and reducing stale results compared with unrestricted and fixed-cadence operation?

| Original gap | Revised treatment |
|---|---|
| G1 Synthetic-to-real | Independent physical-defect dataset; genuine phone physical captures if available |
| G2 Cross-dataset generalization | Frozen external dataset and harmonized labels |
| G3 Few-shot adaptation | Deferred; not required |
| G4 Small-defect loss | Compare 320/416/640 and tight ROI; no continuous tiling |
| G5 Confidence and reliability | Detection correctness calibration, temporal evidence, selective referral |
| G6 Unknown defects | Not claimed; deferred |
| G7 Imaging robustness | Controlled phone captures with quality guidance |
| G8 Efficiency | CPU-aware cadence, end-to-end freshness and utilization benchmark |
| G9 Class imbalance | Per-class recall, FNR and sample support; no claim of solving imbalance |
| G10 Traceability | Board/session history with model/config version and human feedback |

Novelty is a testable system-level contribution: budget-aware continuous PCB detection combined with inexpensive capture-quality checks and selective temporal inspection, evaluated under domain shifts. YOLO, calibration, frame scheduling and temporal voting are known techniques; do not claim any is independently novel or that this is the first such system without a systematic literature review.

## 10. Experimental design and metrics

Run on the same held-out recorded clips replayed at original pacing, with a separate actual live demonstration. Repeat CPU tests for at least 3 runs of 5–10 minutes after warm-up (e.g., 50 inferences); record power mode, background load, thermal conditions, software versions and model hash. Maintain identical checkpoint, resolution and candidate generation unless intentionally varying them.

| ID | Comparison | Main outputs |
|---|---|---|
| E1 | Existing model vs deployed export | Baseline mAP and export parity; source validation input-size study |
| E2 | DeepPCB vs external vs PHONE-PCB | Class-wise recall/FNR, AP, uncertainty |
| E3 | Normal vs each degraded condition | Condition-specific recall and quality referral rate |
| E4 | Single frame vs quality gate vs quality+temporal | False-clear proxy, coverage, false alarms, time-to-first detection |
| E5 | Raw vs calibrated scores (if sufficient) | Held-out ECE/Brier, reliability diagram |
| E6 | Unrestricted vs fixed 5 FPS vs adaptive cadence | Fresh FPS, CPU/RAM, result age, budget violations, drop count |
| E7 | Continuous live end-to-end demonstration | Stream stability, reconnect, stale-state behavior |

Detection metrics: mAP@0.5, mAP@0.5:0.95, per-class precision/recall/FNR = FN/(TP+FN), size-bin recall and sample counts. Report both all-frame ungated detection metrics and selective system outcomes; do not exclude poor images to inflate accuracy. For selective policy, report review/recapture rate, decision coverage (DEFECT FOUND or NO DEFECT OBSERVED divided by total eligible inspections), false-clear proxy (defective inspection sessions ending NO DEFECT OBSERVED divided by all defective sessions), residual wrong decisions among decided sessions, and false alarms on clean samples. Define session duration and ROI coverage in advance and count each board/session once; report defect localization failures separately. Use board-level bootstrap intervals when feasible.

Efficiency metrics: unique inferred frame IDs per second, preview FPS, system/app average and p95 CPU, fraction of seconds above budget, peak memory, model latency, receipt-to-inference wait, pre/postprocess, encoding, receipt-to-result age and stale rate. Phone-to-screen delay requires a separate visual timing experiment; do not label receipt-to-result latency as network or glass-to-glass latency. Log dropped/sampled-out frames separately from inference failures. Report accuracy/speed trade-offs rather than fabricate expected scores.

## 11. Dashboard and traceability

Retain React and FastAPI. Add raw video and live annotated result panels, detected defect name and confidence, actual fresh FPS, CPU usage, result age, camera status, quality guidance and inspection status. Keep the existing upload/report feature as a secondary workflow. SQLite stores one record per saved board/session and important status transition, not every image indefinitely. Save selected evidence frames only; write bounded experiment telemetry to CSV. Suggested fields: session ID, board ID, timestamp, frame ID, ROI, model hash, resolution, class, box, raw/calibrated score if applicable, quality flags, verdict, latency, operator finding and evidence path.

Minimal API: GET /live/preview, GET /live/detections, GET /live/status, POST /inspection/save, GET /inspection/history. The camera and model initialize once in the app lifecycle. Avoid multiple server workers loading duplicate models or multiple camera readers. Use one consumer or cached JPEG per stream and close resources cleanly.

## 12. Software stack and simple repository

Python, OpenCV, Ultralytics, OpenVINO (or ONNX Runtime), NumPy, psutil, FastAPI/Uvicorn, SQLite, React/Vite, Matplotlib; SciPy only for optional calibration. No cloud, CUDA, Redis, message broker, additional vision model, or mandatory ESP32-CAM.

```text
pcb-inspection/
  main.py          # API + worker lifecycle
  camera.py        # capture and latest-frame buffer
  detector.py      # ROI preprocessing, inference, boxes
  inspection.py    # quality, temporal evidence, status
  budget.py        # CPU telemetry and cadence control
  database.py      # inspection sessions
  evaluate.py      # dataset and recorded-clip evaluation
  calibrate.py     # optional confidence calibration
  models/
  data/
  results/
  web/             # existing React application
  requirements.txt
  README.md
```

## 13. Four-week implementation plan

| Week | Deliverables |
|---|---|
| 1 | Recover trained checkpoint, validate six classes, run baseline, benchmark 320/416/640 and get continuous OpenCV live detection running |
| 2 | Implement ROI, quality guidance, latest-frame scheduler and CPU monitoring; collect controlled clips |
| 3 | Add temporal evidence and review policy, evaluate external dataset, compare fixed/adaptive cadence and optional calibration |
| 4 | Integrate dashboard, SQLite, reports, run sustained live tests and prepare research figures/documentation |

Go/no-go: if checkpoint unavailable, obtain a documented PCB-specific lightweight checkpoint before proceeding. If 416 fails small-defect recall, improve ROI/framing or use 640 at lower FPS. If minimum live rate and budget cannot coexist at acceptable detection quality, report the hardware/accuracy limitation rather than silently degrade the task. Reproduce source result where possible but do not halt live prototype development indefinitely if historic provenance cannot be recovered; establish a new documented baseline and explicitly distinguish it.

## 14. Success criteria and limitations

- Continuous automated live detection without snapshot/upload triggers, with distinct IDs and matching annotations.
- Target >=5 fresh detection FPS, minimum demonstration target >=3 FPS with stationary board, subject to measured accuracy and CPU cap; report any unmet target.
- Average system CPU <=50% on lightly loaded machine during sustained run, target app share <=40%, memory <=4 GB; report excursions, p95 and background load.
- Explicit stale/offline and recapture states; no automatic certification of defect-free boards.
- Independently held-out domain/condition evaluation, per-class metrics, comparison with fixed and unrestricted inference, and saved evidence.

Expected deliverables are the local live application, lightweight trained checkpoint/export (subject to availability), annotated evaluation subset, benchmark tables, inspection logs, research figures and report. No guarantee of benchmark accuracy, industrial readiness or publication acceptance is made. Smartphone optics may not resolve microscopic defects; dataset shifts, lighting, motion and missing known-clean boards limit claims. The existing laptop hardware was previously identified but no on-device model benchmark has been performed for this proposal. No extra model training is assumed only if suitable PCB weights are available.

## 15. References and source documents

- Live_PCB_Inspection_Project_Documentation.md, v1.0, 26 November 2026 (main proposal, sections 1–12).
- Project-Proposal-1(1).pdf (original proposal).
- PCB_Defect_Detection_Presentation (1)(1).pdf (six classes, p.7; reported baseline, p.9; existing upload workflow, p.12; planned live enhancements, p.15).
- PCB_Defect_Detection_Research_Gap_Documentation (1)(1).pdf, 13 November 2026 (scope, baseline evidence and G1–G10 research planning).
- Zhou et al., Review of Vision-Based Defect Detection Research and Its Perspectives for Printed Circuit Board, 2023. https://doi.org/10.1016/j.jmsy.2023.08.019
- Bhattacharya and Cloutier, End-to-End Deep Learning Framework for Printed Circuit Board Manufacturing Defect Classification, 2022. https://doi.org/10.1038/s41598-022-16302-3
- Lv et al., A Dataset for Deep Learning Based Detection of Printed Circuit Board Surface Defect, 2024. https://doi.org/10.1038/s41597-024-03656-8
- Rashid et al., PCB-Defect: An Annotated Dataset for Surface Defect Detection in Printed Circuit Boards, 2026 issue. https://doi.org/10.1016/j.dib.2025.112296 ; V1 dataset: https://data.mendeley.com/datasets/vdj74sngvn/1
- Ultralytics YOLOv8 model documentation: https://docs.ultralytics.com/models/yolov8/
- Ultralytics OpenVINO integration: https://docs.ultralytics.com/integrations/openvino/
- OpenVINO CPU performance hints and thread scheduling: https://docs.openvino.ai/2025/openvino-workflow/running-inference/inference-devices-and-modes/cpu-device/performance-hint-and-thread-scheduling.html
