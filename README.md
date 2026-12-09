# FestivalGuard AI — AI-Powered Festival Safety Monitor

**Intelligent Crowd Monitoring & Festival Safety System**

> Experimental AI safety-monitoring MVP built for the **Shortfundly AI Engineer Technical Assessment** by **Dharshan R.**

---

## 1. Project Overview

**FestivalGuard AI** is a local-first computer vision safety monitoring application that processes recorded video, sample clips, local webcams, or RTSP streams in real time on standard CPU laptops (8 GB RAM) with automatic CUDA GPU acceleration when available. It combines pretrained Ultralytics YOLOv8 models and OpenCV optical flow analysis inside a dark control-room Streamlit dashboard backed by SQLite and ReportLab PDF reporting.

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
    DB --> UI[Streamlit Control-Room Dashboard]
    H --> UI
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
- **Professional Dashboard & Reports (`dashboard/`, `utils/report_generator.py`)**:
  - 7-page dark-theme Streamlit control room (`Overview`, `Live Monitoring`, `Incident Management`, `Analytics & Reports`, `Camera & Zone Settings`, `System Health`, `About Project`) plus ReportLab PDF and CSV downloads.

---

## 5. Technology Stack

- **Language:** Python 3.10 / 3.11
- **Dashboard & Charts:** Streamlit, Plotly
- **Computer Vision & AI:** Ultralytics (`YOLOv8n`, `YOLOv8n-Pose`), PyTorch, OpenCV, `lap` (ByteTrack)
- **Data & Storage:** NumPy, Pandas, SQLite
- **Reporting & Auth:** ReportLab, `bcrypt`, `python-dotenv`, `psutil`
- **Testing:** `pytest`

---

## 6. Project Folder Structure

```text
AI Powered Festival Safety Monitor/
├── app.py
├── config.py
├── requirements.txt
├── README.md
├── .gitignore
├── .env.example
├── .streamlit/config.toml
├── core/
│   ├── alert_engine.py
│   ├── model_manager.py
│   ├── risk_engine.py
│   └── zone_manager.py
├── detection/
│   ├── crowd_detector.py
│   ├── fall_detector.py
│   ├── heatmap_generator.py
│   ├── motion_detector.py
│   ├── pathway_detector.py
│   └── video_processor.py
├── dashboard/
│   ├── analytics.py
│   ├── incidents.py
│   ├── live_monitoring.py
│   ├── overview.py
│   ├── settings.py
│   ├── styles.py
│   └── system_health.py
├── utils/
│   ├── auth.py
│   ├── database.py
│   ├── helpers.py
│   └── report_generator.py
├── tests/
│   ├── test_alert_engine.py
│   ├── test_database.py
│   ├── test_risk_engine.py
│   └── test_zone_manager.py
├── docs/
│   ├── architecture.md
│   ├── demo_script.md
│   └── implementation_status.md
├── models/
├── sample_videos/
├── data/
└── outputs/{snapshots,clips,reports}/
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

> **Licensing Note:** Ultralytics YOLOv8 is licensed under AGPL-3.0 (or commercial Ultralytics license). OpenCV, PyTorch, Streamlit, ReportLab, Plotly, NumPy, and Pandas carry their respective open-source licenses.

### 5. Run the Application
```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

---

## 8. User Guide (Quick Start)

1. Launch the app and sign in (or click **Continue in Demo View** / create an initial Admin if no users exist).
2. Go to **Live Monitoring**, pick **Sample Video** or upload an `.mp4`/`.avi`/`.mov`/`.mkv` video, and click **▶ Start Monitoring**.
3. Toggle **Occupancy Heatmap**, **Pose Fall**, **Pathway Block**, or **Optical Flow** in real time.
4. Review generated alerts in **Incident Management** to **Acknowledge**, **Assign**, and **Mark Resolved** with notes.
5. Open **Analytics & Reports** to inspect recorded charts and download the PDF safety report or CSV exports.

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
- **Local Session Auth**: Uses SQLite + `bcrypt` session authentication rather than production JWT/OAuth2.
- **CPU Inference Speed**: On CPU-only laptops, `yolov8n` + `yolov8n-pose` runs around 3–10 FPS depending on resolution and frame interval; `<3s` alert latency is a design target, not a guarantee.

---

## 11. Privacy & Ethical Considerations

- **No Facial Recognition or Identity Tracking**: Only anonymous bounding boxes, transient tracking IDs, and skeleton keypoints are processed.
- **Human-in-the-Loop**: All alerts are treated as suspected candidates requiring human confirmation before field dispatch.
- **No Automated Actuation**: The system never triggers physical gates, sirens, or external emergency services automatically.
- **Prototype Disclaimer**: This application is an experimental safety-monitoring prototype and is **not** a certified emergency management system.

---

**Author:** Dharshan R.
