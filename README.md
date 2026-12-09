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
>
> **Live Hugging Face Space:** [huggingface.co/spaces/dharshxn/festivalguard-ai](https://huggingface.co/spaces/dharshxn/festivalguard-ai) · **Direct App URL:** [dharshxn-festivalguard-ai.hf.space](https://dharshxn-festivalguard-ai.hf.space)

---

## 1. Project Overview

**FestivalGuard AI** is a local-first and cloud-deployable computer vision safety monitoring application that processes recorded video, sample clips, local webcams, or RTSP streams in real time on standard CPU laptops (8 GB RAM) with automatic CUDA GPU acceleration when available. It combines pretrained Ultralytics YOLOv8 models and OpenCV optical flow analysis inside a **React + Material UI** control-room web application backed by a **FastAPI** API/WebSocket/MJPEG server, **SQLAlchemy** persistence (SQLite for local development, PostgreSQL via `DATABASE_URL` for production, Alembic migrations), Argon2id + JWT authentication with refresh-token rotation, multi-channel alert notifications, and **ReportLab** PDF reporting (plus a frozen legacy standalone Streamlit UI in `app.py`).

---

## 2. Problem Statement & Proposed Solution

### Problem Statement
Large public gatherings and festivals face acute operational safety risks: localized overcrowding at stage fronts and entry gates, blocked emergency exits, sudden crowd surges, and delayed recognition of medical falls. Manual CCTV monitoring across multiple feeds suffers from operator fatigue and slow response times.

### Proposed Solution
FestivalGuard AI provides an automated, privacy-preserving monitoring assistant that:
1. Detects and tracks visible people (`YOLOv8n` + `ByteTrack`) without facial recognition or identity storage.
2. Maps detections into user-configured Zones of Interest (`Entry Gate`, `Main Walkway`, `Stage Front`, `Emergency Exit`) — rectangles or drawn polygons — to estimate crowd density and trend.
3. Monitors walkways and emergency exits for sustained occupancy or COCO obstructions (`bicycle`, `car`, `motorcycle`, `chair`, etc.), escalating emergency-route blockages separately.
4. Evaluates human posture keypoints (`YOLOv8n-Pose`) across multiple geometric and temporal cues to flag suspected falls for human confirmation.
5. Measures dense optical flow (`OpenCV Farneback`) to detect sudden movement spikes relative to a rolling baseline, plus counter-flow (vs a per-zone configured expected direction) and gate-bottleneck accumulation.
6. Consolidates findings through a centralized Risk & Alert Engine into the configured database (SQLite local / PostgreSQL production via SQLAlchemy + Alembic), complete with incident snapshots, operator workflow (`Open -> Acknowledged -> Assigned -> In Progress -> Resolved/Closed`, plus Dismiss for false positives), and downloadable ReportLab PDF / CSV reports. An optional CSRNet dense estimator exists but is disabled by default until its checkpoint is retrained and re-evaluated (measured MAE 320.85 — see `docs/model_evaluation.md`).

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
    A --> DB[(SQLAlchemy DB: SQLite dev / PostgreSQL prod - incidents, metrics, users, cameras, events)]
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
- **Sudden Crowd Movement, Counter-Flow & Gate Bottleneck (`detection/motion_detector.py`)**:
  - Computes Farneback dense optical flow over resized grayscale frames masked to enabled zones.
  - Tracks intensity, median flow, high-motion pixel ratio, dominant angle, directional consistency, and rolling baseline deviations; per-zone dominant direction is compared with an operator-configured expected direction (counter-flow stays inactive until configured), and gate zones are evaluated for sustained high/rising occupancy (bottleneck).
- **Occupancy Heatmap (`detection/heatmap_generator.py`)**:
  - Accumulates actual person detection coordinates into a decaying grid with Gaussian blur and `COLORMAP_JET` overlay.
- **Centralized Alert Engine & Incident Management (`core/alert_engine.py`, `utils/database.py`)**:
  - Enforces persistence checks, ~10-second cooldowns, duplicate suppression, snapshot capture, and full database workflow (`Open -> Acknowledged -> Assigned -> In Progress -> Resolved/Closed`, plus Dismiss) with response-time calculations. Every emitted alert also records a `detection_events` evidence row.
- **Professional Control-Room Web App & Reports (`frontend/`, `api/`, `utils/report_generator.py`)**:
  - **Primary Web Stack:** 11-nav React + Material UI control room (`Overview`, `Live Monitoring`, `Camera Management`, `Venue Map & Zones` incl. polygon drawing, `Incident Management`, `Analytics & Reports`, `Dataset Management`, `Model Management`, `Settings & Admin`, `Audit Logs`, `System Health`) with navy sidebar, permission-filtered navigation, JWT (Argon2id passwords, refresh rotation, lockout) + RBAC authentication, live MJPEG + browser-transcoded H.264/WebM source playback, WebSocket telemetry with reconnect, Leaflet venue zone mapping, Chart.js analytics, and ReportLab PDF / CSV downloads.
  - **Legacy Standalone Stack (`app.py`, `dashboard/`):** This system also includes the original 7-page dark-theme Streamlit + Plotly control-room dashboard (`Overview`, `Live Monitoring`, `Incident Management`, `Analytics & Reports`, `Camera & Zone Settings`, `System Health`, `About Project`) sharing the exact same `core/`, `detection/`, and `utils/` engine.

---

## 5. Technology Stack

- **Backend & API:** Python 3.10 / 3.11, FastAPI, Uvicorn, WebSockets, Pydantic, HTTP Range Video Streaming
- **Frontend Dashboard & Charts:** React 18, Vite, Material UI (`@mui/material`), Chart.js (`react-chartjs-2`), Leaflet (`react-leaflet`), Axios
- **Computer Vision & AI:** Ultralytics (`YOLOv8n`, `YOLOv8n-Pose`), PyTorch, OpenCV, `lap` (ByteTrack), `ffmpeg` (H.264 browser transcoding)
- **Data & Storage:** NumPy, Pandas, SQLAlchemy 2.0 (SQLite local / PostgreSQL via `DATABASE_URL`), Alembic migrations
- **Reporting, Auth & Ops:** ReportLab, HS256 JWT + RBAC with rotating refresh tokens, Argon2id (legacy bcrypt still verifies), `python-dotenv`, `psutil`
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
│           ├── AuditLogsPage.jsx
│           ├── CamerasPage.jsx
│           ├── DatasetsModelsPage.jsx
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
├── db/                         # SQLAlchemy models + DATABASE_URL session factory
│   ├── models.py
│   └── session.py
├── migrations/                 # Alembic (baseline 0001, additive)
├── detection/
│   ├── crowd_detector.py
│   ├── csrnet_detector.py      # optional dense crowd (experimental checkpoint)
│   ├── fall_detector.py
│   ├── heatmap_generator.py
│   ├── motion_detector.py
│   ├── pathway_detector.py
│   └── video_processor.py
├── scripts/                    # setup/start/verify (ps1) + create_admin, validate_*, evaluate_models, run_demo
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
# Set a strong FESTIVALGUARD_JWT_SECRET (see .env.example for a generator one-liner).
# DATABASE_URL defaults to SQLite (data/festivalguard.db); for PostgreSQL use e.g.
# DATABASE_URL=postgresql+psycopg://festivalguard:<password>@127.0.0.1:5432/festivalguard
```
Or simply run `.\scripts\setup.ps1` (creates the venv, installs deps, seeds `.env`, migrates).

### 3b. Database migrations & first Admin
```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head   # additive; existing data preserved
.\.venv\Scripts\python.exe scripts\create_admin.py   # interactive, hidden password prompt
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
.\.venv\Scripts\python.exe -m uvicorn api.main:app --reload --host 127.0.0.1 --port 8080
```
Open `http://127.0.0.1:8080`FastAPI serves the built React app from `frontend/dist/`).

For local development with Vite hot reload (`http://localhost:5173`), run the FastAPI backend on port `8080`(matching `frontend/vite.config.js`) and `npm run dev` inside `frontend/`.

### 6. Run Legacy Standalone Streamlit Dashboard (Optional)
This repository also keeps the standalone Streamlit + Plotly UI sharing the same AI pipeline and SQLite database:
```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

### 7. Free Cloud & Docker Deployment (Hugging Face Spaces / Docker)
- **Live Hugging Face Space:** [huggingface.co/spaces/dharshxn/festivalguard-ai](https://huggingface.co/spaces/dharshxn/festivalguard-ai)
- **Direct App URL:** [dharshxn-festivalguard-ai.hf.space](https://dharshxn-festivalguard-ai.hf.space) (`Gradio` / `ZeroGPU` SDK via `hf_app.py` + `packages.txt` + prebuilt `frontend/dist/`, `app_port: 7860`)

Or run locally via Docker Compose:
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

Executed `pytest tests/ -q` inside `.venv` on Windows (Python 3.10.11, CPU) on 2026-12-09:
- **36 passed** (21 pre-existing + 15 new in `tests/test_m_features.py`), covering:
  - Point-in-zone (rectangle **and polygon**), bottom-center, density tiers & occupancy fallback
  - Overcrowding/pathway/fall/surge persistence, cooldown & duplicate prevention
  - Counter-flow & gate-bottleneck detection and alert emission
  - SQLAlchemy persistence across restarts, `DATABASE_URL` resolution (SQLite + PostgreSQL URL forms), analytics summary
  - Argon2id + legacy bcrypt verification, login lockout, refresh rotation/reuse detection, logout revocation, password change, settings validation
  - Camera registry + verified-frame connection test, incident In Progress/Dismiss lifecycle
  - CSRNet strict checkpoint load + finite inference, ReportLab PDF & CSV generation
  - Real `yolov8n.pt` + `yolov8n-pose.pt` MP4 video frame integration and background worker lifecycle
- Frontend: `npm run build` succeeds. Ruff (pyflakes/syntax scope in `ruff.toml`) clean.
- Measured model results (CSRNet MAE 320.85 on 32 ShanghaiTech val images; pipeline
  118–191 ms/frame CPU) are documented in `docs/model_evaluation.md` — event-level
  precision/recall is NOT EVALUATED (no annotated ground-truth clips in-repo).
- Full local verification: `.\scripts\verify_project.ps1 -BuildFrontend`.

### 9b. Model Validation & Evaluation Snapshot (`notebooks/FestivalGuard_Model_Building_and_Evaluation.ipynb`)

Observed metrics recorded from executed cells in [FestivalGuard_Model_Building_and_Evaluation.ipynb](notebooks/FestivalGuard_Model_Building_and_Evaluation.ipynb) and [docs/model_evaluation.md](docs/model_evaluation.md) (CPU, Windows, Python 3.10.11):

| Component / Evaluation | Dataset / Scope | Validation / Evaluation Metrics | Notes |
|---|---|---|---|
| **YOLOv8 Fine-Tuning (`Cell 3`)** | `datasets/festival_crowd/labels/` | **NOT EVALUATED** (`RUN_YOLO_TRAINING=False`) | No bounding-box `.txt` labels present; live app uses pretrained `yolov8n.pt` |
| **CSRNet Synthetic Smoke (`Cell 4`)** | 12 synthetic dot scenes (`8` train / `4` val, `3` epochs) | Ep 1: `MAE 23.16 / RMSE 25.06` · **Ep 2: `MAE 13.87 / RMSE 16.81`** · Ep 3: `MAE 28.49 / RMSE 30.03` | Saved `models/csrnet_festival_smoke.pth` |
| **CSRNet ShanghaiTech (`Cell 5`)** | Capped CPU run (`64` train / `32` val `.jpg + .mat`, `2` epochs) | Ep 1: `Train MSE 760.09 \| Val MAE 361.64 \| Val RMSE 550.00` · **Ep 2: `Train MSE 726.06 \| Val MAE 357.65 \| Val RMSE 546.04`** | Saved `models/csrnet_shanghaitech_best.pth` |
| **CSRNet Eval (`scripts/evaluate_models.py`)** | `32` ShanghaiTech `val` images (`mean GT = 528.06`) | `MAE = 320.85` · `RMSE = 492.41` · `Bias = -238.19` · `185.2 ms/frame` | Near-constant predictions (`~270–330`); disabled by default (`enable_csrnet=false`) |
| **Fall Posture Cues (`Cell 6`)** | `20` synthetic keypoint templates (`10` upright / `10` fallen) | `Precision = 1.000` · `Recall = 1.000` · `F1 = 1.000` · `False Alarms/Hr = 0.0` | Synthetic template check only; real-world fall metrics **NOT EVALUATED** (no GT) |
| **Optical Flow Features (`Cell 7`)** | `19` sampled frames (`demo_festival_clip.mp4`) | `mean_mag = 3.050 (max 5.595)` · `divergence = 0.033 (max 0.436)` · `motion_entropy = 0.314 (max 0.983)` · `counter_flow_score = 0.043 (max 0.822)` | Summary statistics (`df_flow.describe()`) |
| **CSRNet CPU Latency (`Cell 8`)** | `10` runs (`1x3x256x384`, PyTorch CPU) | `149.00 ms` avg (`6.7 FPS`) | ONNX export skipped (`onnx` not installed in `.venv`) |
| **E2E Pipeline Latency (`Cell 9`)** | `10` sampled frames (`demo_festival_clip.mp4`, `imgsz=416`, CPU) | `307.1 ms/frame` (`3.26 FPS`, all modules active) · `Peak Visible People = 3` | Compare `117.8 ms/frame` (`8.49 FPS`) with pose disabled in `evaluation_20261209_185434.json` |

#### CSRNet Density Map Validation Snapshot (`Cell 4` Output)
![CSRNet Ground Truth vs Predicted Density Map](docs/csrnet_density_snapshot.png)

---

## 10. MVP vs. 12-Week Specification & Known Limitations

See [docs/implementation_tracker.md](docs/implementation_tracker.md) and [docs/final_completion_report.md](docs/final_completion_report.md) for the complete, evidence-based status.

- **Single AI Stream at a Time**: The camera registry supports many cameras, but one inference engine runs at a time to stay within 8 GB RAM CPU limits (simultaneous multi-stream inference needs GPU-class hardware).
- **CSRNet Checkpoint Is Weak**: The bundled checkpoint measures MAE 320.85 people on 32 ShanghaiTech val images (near-constant predictions). CSRNet is load-verified and wired in, but disabled by default and labelled experimental until retrained on GPU and re-evaluated.
- **PostgreSQL Live Verification Pending**: Models/migrations are PostgreSQL-portable and `DATABASE_URL` is fully wired, but no PostgreSQL server was available on the dev machine (`psql` absent) — live-PG verification is a tracked blocker, not a completed check. SQLite remains the verified local backend; existing records are preserved across migrations.
- **Snapshots Only**: Captures incident JPEG snapshots (`outputs/snapshots/`); rolling MP4 clip saving is not implemented.
- **Event Metrics Not Evaluated**: No time-annotated ground-truth clips exist in-repo, so fall/pathway/motion precision/recall are reported as NOT EVALUATED (module logic is unit-tested synthetically).
- **CPU Inference Speed**: Measured 118 ms/frame (pose off) to 191 ms/frame (pose on) on the demo clip; alert latency additionally includes configured persistence windows, so `<3s` end-to-end is a target, not a guarantee.
- **Track Entry/Exit Semantics**: Counts are ByteTrack appearance/disappearance events in-session; occlusion can inflate exits. IDs are anonymous and transient (no identification).

---

## 11. Privacy & Ethical Considerations

- **No Facial Recognition or Identity Tracking**: Only anonymous bounding boxes, transient tracking IDs, and skeleton keypoints are processed.
- **Human-in-the-Loop**: All alerts are treated as suspected candidates requiring human confirmation before field dispatch.
- **No Automated Actuation**: The system never triggers physical gates, sirens, or external emergency services automatically.
- **Prototype Disclaimer**: This application is an experimental safety-monitoring prototype and is **not** a certified emergency management system.

---

**Author:** Dharshan R.
