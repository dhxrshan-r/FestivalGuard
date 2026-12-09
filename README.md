---
title: FestivalGuard AI
emoji: 🛡️
colorFrom: blue
colorTo: indigo
sdk: gradio
sdk_version: 5.23.0
python_version: "3.10"
app_file: hf_app.py
app_port: 7860
---

# FestivalGuard AI — AI-Powered Festival Safety Monitor

**Intelligent Crowd Monitoring & Festival Safety System**

> Experimental AI safety-monitoring MVP built for the **Shortfundly AI Engineer Technical Assessment** by **Dharshan R.**

---

## 1. Project Overview

**FestivalGuard AI** is a local-first and cloud-deployable computer vision safety monitoring application that processes recorded video, sample clips, local webcams, or RTSP streams in real time on standard CPU laptops (8 GB RAM) with automatic CUDA GPU acceleration when available. It combines pretrained Ultralytics YOLOv8 models and OpenCV optical flow analysis inside a **React + Material UI** control-room web application backed by a **FastAPI** API/WebSocket/MJPEG server, **SQLite** persistence, multi-channel alert notifications, and **ReportLab** PDF reporting (plus a legacy standalone Streamlit UI in `app.py`).

---

## 2. Problem Statement & Proposed Solution

### Problem Statement
Large public gatherings and festivals face acute operational safety risks: localized overcrowding at stage fronts and entry gates, blocked emergency exits, sudden crowd surges, and delayed recognition of medical falls. Manual CCTV monitoring across multiple feeds suffers from operator fatigue and slow response times.

### Proposed Solution
FestivalGuard AI provides an automated, privacy-preserving monitoring assistant that:
1. Detects and tracks visible people (`YOLOv8n` + `ByteTrack`) without facial recognition or identity storage.
2. Maps detections into user-configured Zones of Interest (`Entry Gate`, `Main Walkway`, `Stage Front`, `Emergency Exit`) to estimate crowd density and trend.
3. Monitors walkways and emergency exits for sustained occupancy or COCO obstructions (`bicycle`, `car`, `motorcycle`, `chair`, etc.).
4. Evaluates human posture keypoints (`YOLOv8n-Pose`) across multiple geometric and temporal cues to flag suspected falls for human confirmation.
5. Measures dense optical flow (`OpenCV Farneback`) to detect sudden movement spikes relative to a rolling baseline.
6. Consolidates findings through a centralized Risk & Alert Engine into SQLite, complete with incident snapshots, operator workflow (`Open -> Acknowledged -> Assigned -> Resolved`), and downloadable ReportLab PDF / CSV reports.

---

## 3. System Architecture

```mermaid
flowchart LR
    V[Video Input: File / Webcam / RTSP] --> C[OpenCV VideoCapture & Interval Skip]
    C --> D[YOLOv8n + ByteTrack]
    C --> P[YOLOv8n-Pose]
    C --> M[Farneback Optical Flow]
    D --> Z[ZoneManager: Count & Est. Density]
    D --> W[PathwayDetector: Blockage Timer]
    D --> H[HeatmapGenerator: Occupancy Overlay]
    Z --> R[RiskEngine]
    W --> R
    P --> R
    M --> R
    R --> A[AlertEngine: Persistence, 10s Cooldown, Snapshots]
    A --> DB[(SQLite: incidents, metrics, settings, users)]
    DB --> API[FastAPI Backend: REST, WebSocket Telemetry, MJPEG & H.264 Stream]
    H --> API
    API --> UI[React + MUI + Chart.js + Leaflet Control-Room Web App]
    DB --> ST["Legacy Standalone UI: Streamlit + Plotly (app.py)"]
    H --> ST
    DB --> PDF[ReportLab PDF & CSV Reports]
```

---

## 4. Key Features & AI Detection Methodology

- **Crowd Counting & Density Estimation (`detection/crowd_detector.py`, `core/zone_manager.py`)**:
  - Uses pretrained `yolov8n.pt` (COCO class `0: person`) and optional `ByteTrack` tracking.
  - Determines zone membership from the bounding-box bottom-center point.
  - Computes `Estimated Density = Visible Count / Configured Zone Area (m²)` (displays raw count when area is unconfigured).
  - Applies configurable demonstration thresholds (`Low < 1.0`, `Moderate 1.0–<2.0`, `High 2.0–<4.0`, `Critical >= 4.0` ppl/m²) and a lightweight linear regression trend (`Increasing`, `Stable`, `Decreasing`).
- **Pathway Blockage Detection (`detection/pathway_detector.py`)**:
  - Evaluates ROI occupancy and COCO obstruction objects inside pathway zones.
  - Triggers `Blocked` only after occupancy exceeds thresholds for a configurable duration (default `5.0s`), resetting automatically when cleared.
- **Fall & Lying-Person Candidate Detection (`detection/fall_detector.py`)**:
  - Uses `yolov8n-pose.pt` keypoints (nose, shoulders, hips, knees, ankles) with confidence filtering.
  - Combines 5 cues: torso angle from vertical, bounding-box aspect ratio, shoulder-hip vertical collapse, sudden posture change, and sustained duration (default `2.5s`) before flagging `Possible Fall` or `Sustained Lying Posture`.
- **Sudden Crowd Movement (`detection/motion_detector.py`)**:
  - Computes Farneback dense optical flow over resized grayscale frames masked to enabled zones.
  - Tracks intensity, median flow, high-motion pixel ratio, dominant angle, directional consistency, and rolling baseline deviations.
- **Occupancy Heatmap (`detection/heatmap_generator.py`)**:
  - Accumulates actual person detection coordinates into a decaying grid with Gaussian blur and `COLORMAP_JET` overlay.
- **Centralized Alert Engine & Incident Management (`core/alert_engine.py`, `utils/database.py`)**:
  - Enforces persistence checks, ~10-second cooldowns, duplicate suppression, snapshot capture, and full SQLite workflow (`Open -> Acknowledged -> Assigned -> Resolved`) with response-time calculations.
- **Professional Control-Room Web App & Reports (`frontend/`, `api/`, `utils/report_generator.py`)**:
  - **Primary Web Stack:** 7-page React + Material UI control room (`Overview`, `Live Monitoring`, `Venue Map & Zones`, `Incident Management`, `Analytics & Reports`, `Settings & Admin`, `System Health`) with JWT + RBAC authentication, live MJPEG + browser-transcoded H.264/WebM source playback, WebSocket telemetry, Leaflet venue zone mapping, Chart.js analytics, and ReportLab PDF / CSV downloads.
  - **Legacy Standalone Stack (`app.py`, `dashboard/`):** This system also includes the original 7-page dark-theme Streamlit + Plotly control-room dashboard (`Overview`, `Live Monitoring`, `Incident Management`, `Analytics & Reports`, `Camera & Zone Settings`, `System Health`, `About Project`) sharing the exact same `core/`, `detection/`, and `utils/` engine.

---

## 5. Technology Stack

- **Backend & API:** Python 3.10 / 3.11, FastAPI, Uvicorn, WebSockets, Pydantic, HTTP Range Video Streaming
- **Frontend Dashboard & Charts:** React 18, Vite, Material UI (`@mui/material`), Chart.js (`react-chartjs-2`), Leaflet (`react-leaflet`), Axios
- **Computer Vision & AI:** Ultralytics (`YOLOv8n`, `YOLOv8n-Pose`), PyTorch, OpenCV, `lap` (ByteTrack), `ffmpeg` (H.264 browser transcoding)
- **Data & Storage:** NumPy, Pandas, SQLite
- **Reporting, Auth & Ops:** ReportLab, HS256 JWT + RBAC, `bcrypt`, `python-dotenv`, `psutil`
- **Deployment & Testing:** Docker (multi-stage build), Docker Compose, Render Blueprint (`render.yaml`), `pytest`
- **Legacy Standalone Dashboard Stack (Also Included):** Streamlit, Plotly (`app.py`, `dashboard/`, `.streamlit/config.toml`) sharing the same AI detection and SQLite backend

---

## 6. Project Folder Structure

```text
AI Powered Festival Safety Monitor/
├── api/
│   ├── main.py
│   ├── schemas.py
│   └── security.py
├── frontend/
│   ├── index.html
│   ├── package.json
│   ├── vite.config.js
│   └── src/
│       ├── api/client.js
│       ├── components/StatusChip.jsx
│       └── pages/
│           ├── AnalyticsPage.jsx
│           ├── IncidentsPage.jsx
│           ├── LiveMonitoringPage.jsx
│           ├── LoginPage.jsx
│           ├── OverviewPage.jsx
│           ├── SettingsPage.jsx
│           ├── SystemHealthPage.jsx
│           └── VenueMapPage.jsx
├── core/
│   ├── alert_engine.py
│   ├── model_manager.py
│   ├── notifier.py
│   ├── risk_engine.py
│   └── zone_manager.py
├── detection/
│   ├── crowd_detector.py
│   ├── fall_detector.py
│   ├── heatmap_generator.py
│   ├── motion_detector.py
│   ├── pathway_detector.py
│   └── video_processor.py
├── utils/
│   ├── auth.py
│   ├── database.py
│   ├── helpers.py
│   └── report_generator.py
├── dashboard/                  # Legacy standalone Streamlit + Plotly dashboard
│   ├── analytics.py
│   ├── incidents.py
│   ├── live_monitoring.py
│   ├── overview.py
│   ├── settings.py
│   ├── styles.py
│   └── system_health.py
├── app.py                      # Legacy Streamlit entry point
├── .streamlit/config.toml      # Legacy Streamlit theme & upload settings
├── config.py
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
├── render.yaml
├── README.md
├── .gitignore
├── .env.example
├── tests/
│   ├── test_alert_engine.py
│   ├── test_api.py
│   ├── test_app_startup.py
│   ├── test_database.py
│   ├── test_notifier.py
│   ├── test_risk_engine.py
│   └── test_zone_manager.py
├── docs/
│   ├── architecture.md
│   ├── demo_script.md
│   └── implementation_status.md
├── models/
├── sample_videos/
├── data/
└── outputs/{snapshots,clips,reports,video_cache}/
```

---

## 7. Installation & Execution

### 1. Create and Activate Virtual Environment (Windows PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 2. Install Dependencies
```powershell
pip install -r requirements.txt
```

### 3. Configure Environment Variables (Optional)
```powershell
Copy-Item .env.example .env
# Edit .env to set initial Admin / Operator / Volunteer passwords if using local login
```

### 4. Model Weights Setup
Pretrained `yolov8n.pt` and `yolov8n-pose.pt` weights download automatically on first use when internet access is available and are stored in `models/`. To run offline, place `yolov8n.pt` and `yolov8n-pose.pt` manually inside the `models/` folder.

> **Licensing Note:** Ultralytics YOLOv8 is licensed under AGPL-3.0 (or commercial Ultralytics license). FastAPI, React, Material UI, Chart.js, Leaflet, OpenCV, PyTorch, ReportLab, NumPy, Pandas, and Streamlit carry their respective open-source licenses.

### 5. Build Frontend & Run the Production Web App (FastAPI + React)
```powershell
cd frontend
npm install
npm run build
cd ..
.\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```
Open `http://127.0.0.1:8000` (FastAPI serves the built React app from `frontend/dist/`).

For local development with Vite hot reload (`http://localhost:5173`), run the FastAPI backend on port `8000` (matching `frontend/vite.config.js`) and `npm run dev` inside `frontend/`.

### 6. Run Legacy Standalone Streamlit Dashboard (Optional)
This repository also keeps the standalone Streamlit + Plotly UI sharing the same AI pipeline and SQLite database:
```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

### 7. Free Cloud & Docker Deployment (Hugging Face Spaces / Docker)
Deploy **for free with no credit card required (16 GB RAM, 2 vCPU)** on Hugging Face Spaces using the Gradio SDK (`hf_app.py` + `packages.txt` + prebuilt `frontend/dist/` configured in this `README.md` header) or run locally via Docker Compose:
```powershell
docker compose up --build
```

---

## 8. User Guide (Quick Start)

1. Launch the app and sign in with your seeded credentials (`admin` / `operator` / `volunteer` from `.env`, or create an initial Admin if no users exist).
2. Go to **Live Monitoring**, pick **Sample Video**, upload an `.mp4`/`.avi`/`.mov`/`.mkv` video, or choose **Local Webcam** / **RTSP**, and click **Start** (switch between **AI Annotated Stream** and **Original Video Player** anytime).
3. Toggle **Occupancy Heatmap**, **Pose Fall**, **Pathway Block**, or **Optical Flow** in real time.
4. Review generated alerts in **Incident Management** to **Acknowledge**, **Assign**, and **Resolve** with notes, or inspect zones on **Venue Map & Zones**.
5. Open **Analytics & Reports** to inspect recorded Chart.js charts and download the PDF safety report or CSV exports.

---

## 9. Testing Results

Executed `pytest tests/ -v` inside `.venv` on Windows (Python 3.10.11, CPU):
- **13 passed in 18.12s**, covering:
  - Point-in-zone & bottom-center calculation (`test_zone_manager.py`)
  - Density calculation & threshold tiers (`test_zone_manager.py`)
  - Overcrowding persistence, cooldown & duplicate prevention (`test_alert_engine.py`)
  - Pathway blockage timing & timer reset (`test_risk_engine.py`)
  - Pose fall candidate cues vs upright posture (`test_risk_engine.py`)
  - Optical flow movement spike & risk aggregation (`test_risk_engine.py`)
  - SQLite incident lifecycle, persistence across restarts & response times (`test_database.py`)
  - ReportLab PDF & CSV generation (`test_database.py`)
  - Real `yolov8n.pt` + `yolov8n-pose.pt` MP4 video frame integration (`test_database.py`)
  - Background `VideoProcessor` thread lifecycle & dashboard module imports (`test_app_startup.py`)

---

## 10. MVP vs. 12-Week Specification & Known Limitations

See [docs/implementation_status.md](docs/implementation_status.md) for the complete feature matrix.

- **Single Stream per Session**: Designed for 1 active video stream at a time to stay within 8 GB RAM CPU limits (multi-camera grid deferred).
- **Rectangular ROI Zones**: Uses normalized rectangular coordinates instead of interactive freehand polygons.
- **Snapshots Only**: Captures incident JPEG snapshots (`outputs/snapshots/`); rolling MP4 clip saving is not implemented in this MVP.
- **Local Session & JWT Auth**: Uses SQLite + `bcrypt` user accounts with HS256 JWT + RBAC in the FastAPI backend rather than external OAuth2/SSO providers.
- **CPU Inference Speed**: On CPU-only laptops, `yolov8n` + `yolov8n-pose` runs around 3–10 FPS depending on resolution and frame interval; `<3s` alert latency is a design target, not a guarantee.

---

## 11. Privacy & Ethical Considerations

- **No Facial Recognition or Identity Tracking**: Only anonymous bounding boxes, transient tracking IDs, and skeleton keypoints are processed.
- **Human-in-the-Loop**: All alerts are treated as suspected candidates requiring human confirmation before field dispatch.
- **No Automated Actuation**: The system never triggers physical gates, sirens, or external emergency services automatically.
- **Prototype Disclaimer**: This application is an experimental safety-monitoring prototype and is **not** a certified emergency management system.

---

**Author:** Dharshan R.
