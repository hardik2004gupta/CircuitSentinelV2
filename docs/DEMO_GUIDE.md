# Circuit Sentinal V2 — Demo Guide

This guide covers how to run the full live inspection demonstration. It assumes the system has already been set up via `SETUP.bat`.

---

## Prerequisites

| Requirement | Details |
|-------------|---------|
| Laptop | Windows 10/11, Intel Core i5+ (Tiger Lake or later recommended) |
| RAM | ≥8 GB free |
| Python | 3.10–3.14 in PATH |
| Node.js | LTS (18+) in PATH |
| PCB checkpoint | `models/best.pt` (SHA-256: `4cd8dba8c49c24d3661b7b2ffde0ea30c050a79a7be42a29da4284bc4cf5952a`) |
| OpenVINO export | `models/best_openvino_model/` directory |
| Smartphone | Any Android/iOS device with an IP camera or MJPEG streaming app |
| Wi-Fi | Laptop and smartphone on the same local network |

---

## One-Click Launch

Double-click `START.bat` in the project root.

The launcher:
1. Verifies the virtual environment and model are present
2. Builds the production frontend if `web/dist/` is missing
3. Starts the backend on `http://127.0.0.1:8000/`
4. Waits up to 30 seconds for the server to become healthy
5. Opens the browser automatically

If the launcher reports an error, see the **Troubleshooting** section below.

---

## First-Time Setup

Run `SETUP.bat` once before the first launch. It:
- Creates `.venv/` and installs Python dependencies
- Creates `storage/` and `storage/evidence/` directories
- Copies `.env.example` → `.env` (edit to customise settings)
- Checks for `models/best.pt` and the OpenVINO export
- Installs frontend dependencies and builds `web/dist/`

---

## Connecting the Camera

### MJPEG URL format

The backend accepts an MJPEG stream URL. Any smartphone IP camera app that serves MJPEG works. Common URL patterns:

| App | Example URL |
|-----|-------------|
| IP Webcam (Android) | `http://192.168.x.x:8080/video` |
| DroidCam | `http://192.168.x.x:4747/mjpegfeed` |
| EpocCam (iOS) | `http://192.168.x.x:2271/live` |
| Any generic MJPEG | `http://<phone_ip>:<port>/stream` |

### Steps

1. Install an IP camera app on your smartphone.
2. Connect the smartphone to the same Wi-Fi network as the laptop.
3. Note the stream URL the app displays.
4. In the Circuit Sentinal V2 frontend, navigate to **System** → **Camera**.
5. Enter the MJPEG stream URL and click **Connect**.
6. The camera state will transition from `NOT_CONNECTED` → `CONNECTING` → `STREAMING`.

If the camera fails to connect, verify the smartphone IP is reachable from the laptop (`ping <phone_ip>`) and that the app's firewall is not blocking connections.

---

## Running the Live Inspection Demo

1. Place a PCB in the camera's field of view.
2. Navigate to **Live** in the left rail.
3. The raw camera preview appears in the top section.
4. Quality indicators (blur, brightness, framing) appear under **Frame Quality**.
5. The inference engine runs at the adaptive rate shown in **Compute Budget**.
6. Detections appear overlaid on the annotated frame with class labels and confidence.
7. The **Verdict** panel shows the current decision state:
   - `UNAVAILABLE` — no fresh frame
   - `RECAPTURE_REQUIRED` — quality or framing fail
   - `REVIEW_REQUIRED` — provisional evidence, below confirmation threshold
   - `DEFECT_FOUND` — confirmed by temporal consistency policy (2-of-3 frames)
   - `NO_DEFECT_OBSERVED` — no candidate detected under current policy

> **Note:** `NO_DEFECT_OBSERVED` does not certify a defect-free board. It means no candidate met the reporting threshold in the current observation window.

---

## Starting an Inspection Session

1. Click **Start Session** in the Live view header.
2. The session records telemetry, verdicts, and evidence images to `storage/inspections.db`.
3. Click **End Session** when inspection is complete.
4. The completed session appears in **History**.

---

## Reviewing History and Exporting Evidence

1. Navigate to **History** in the left rail.
2. Select a session to view the verdict timeline and evidence thumbnails.
3. Click **Export CSV** to download the evidence table for the selected session.
4. Click an evidence thumbnail to view the full annotated JPEG.

---

## Research Lab

Navigate to **Lab** to view:
- Inspection run statistics (run duration, frame counts, quality rejection rate)
- Verdict distribution (DEFECT_FOUND / NO_DEFECT_OBSERVED / REVIEW_REQUIRED / RECAPTURE_REQUIRED)
- Phase 9 preliminary evaluation results (E6, E8, E9 experiments)

All research data shown is real measured data. No synthetic metrics are displayed.

---

## System Console

Navigate to **System** to view:
- Live telemetry: CPU, RAM, inference FPS, detection latency
- Camera and detector health indicators
- Database size and evidence storage usage
- Camera URL configuration

---

## 30-Minute Endurance Test (Gate C Verification)

To verify sustained operation under CPU budget:

1. Launch the system with `START.bat`.
2. Connect the smartphone camera.
3. Start an inspection session.
4. Leave the system running for 30 minutes with the browser open and PCB in frame.
5. Observe:
   - System CPU (Task Manager): target ≤50%
   - Application CPU (System console): target ≤35–40%
   - RAM: target ≤4 GB combined
   - Inference FPS: should remain at 3–8 FPS throughout
   - No crash, freeze, or memory leak

Record the final telemetry values for the FINAL_RELEASE_REPORT.

---

## Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| `SETUP.bat` says Python not found | Python not in PATH | Add Python to PATH or install from python.org |
| `START.bat` says OpenVINO model not found | Model not exported | Run `scripts/export_model.py` |
| Browser opens but shows blank page | Build missing or stale | Delete `web/dist/` and re-run `START.bat` |
| Camera shows NOT_CONNECTED | Wrong URL or firewall | Verify URL and phone IP; test with `curl <url>` |
| CPU exceeds 50% | Competing processes | Close other apps; reduce background load |
| Verdict always RECAPTURE_REQUIRED | Poor lighting or blur | Improve lighting; hold camera steady |
| WebSocket disconnects repeatedly | Backend restarted while browser open | Reload the browser tab |

---

## Key Configuration Variables (`.env`)

| Variable | Default | Description |
|----------|---------|-------------|
| `CAMERA_URL` | (empty) | MJPEG stream URL |
| `REPORTING_CONF` | `0.30` | Minimum confidence for a detection to trigger a verdict |
| `TARGET_CPU_PCT` | `50` | Total system CPU budget percentage |
| `MAX_DETECTION_FPS` | `8` | Inference rate ceiling (adaptive scheduler may reduce) |
| `CORS_ALLOW_ORIGIN` | `http://localhost:3000` | Dev CORS origin; not needed when using `START.bat` |

Edit `.env` to override. The backend reads these at startup.
