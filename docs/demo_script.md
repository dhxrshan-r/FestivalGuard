# FestivalGuard AI — 3–5 Minute Demonstration Script

**Presenter:** Dharshan R.  
**Target Duration:** 3 to 5 minutes  

---

### 1. Project Introduction (0:00 – 0:25)
- Introduce **FestivalGuard AI — Intelligent Crowd Monitoring & Festival Safety System**, built for the Shortfundly AI Engineer technical assessment.
- Explain the objective: a local-first, CPU-friendly (8 GB RAM) computer vision safety monitoring MVP using pretrained YOLOv8n, YOLOv8n-Pose, OpenCV optical flow, SQLite, ReportLab, and Streamlit.

### 2. Problem Statement & Architecture (0:25 – 0:55)
- Highlight festival safety challenges: hidden overcrowding bottlenecks, blocked emergency exits, sudden crowd surges, and delayed detection of medical/fall incidents.
- Briefly walk through the pipeline on the **About Project** / architecture diagram: Video Capture -> YOLOv8n + ByteTrack -> Zone Analysis -> Pathway Blockage -> Pose Fall Detection -> Optical Flow -> Risk Engine -> Alert Engine -> SQLite -> Live Dashboard & PDF Reports.

### 3. Camera & Zone Configuration (0:55 – 1:25)
- Open **Camera & Zone Settings**.
- Show the four predefined editable zones (`Entry Gate`, `Main Walkway`, `Stage Front`, `Emergency Exit`), normalized ROI coordinates, physical zone area (`m²`) for estimated density, and pathway toggles.
- Show the **Live Zone Layout Preview** and configurable thresholds (confidence, density tiers, blockage persistence, fall persistence, 10s alert cooldown).

### 4. Live Monitoring & AI Inference (1:25 – 2:45)
- Open **Live Monitoring**.
- Select **Sample Video** (`demo_festival_clip.mp4`) or upload an `.mp4` crowd clip and click **Start Monitoring**.
- Point out:
  - Non-blocking background processing with `Active` status badge and live FPS.
  - Real YOLOv8n bounding boxes, ByteTrack tracking IDs, and confidence scores.
  - Real-time zone overlays showing visible count, estimated density (`ppl/m²`), and Green/Yellow/Orange/Red tier colors.
  - Toggle **Occupancy Heatmap** on/off to show the detection-based occupancy overlay (noting it is an occupancy visualization, not a calibrated CSRNet map).
  - Show **Pose Fall Detection** skeletons and explain the 5-cue persistence filter requiring human verification.
  - Show **Pathway Status** (`Clear` / `Partially Occupied` / `Blocked`) and **Optical Flow** motion intensity & direction arrows.
  - Point out the **Live Alert Feed** and toast notification when an alert triggers after its persistence window.

### 5. Incident Management Workflow (2:45 – 3:25)
- Open **Incident Management**.
- Show persisted incidents in SQLite with captured JPEG snapshots, video timestamps, severity badges, and recommended actions.
- Demonstrate filtering by severity/type/status, clicking **Acknowledge**, assigning to a volunteer/operator, and clicking **Mark Resolved** with resolution notes.
- Point out the automatically calculated average acknowledgement and resolution times.

### 6. Analytics, System Health & PDF Report (3:25 – 4:10)
- Open **Analytics & Reports** to show real recorded crowd count, estimated density, motion intensity, and incident breakdown charts.
- Click **Generate PDF Safety Report** and download `FestivalGuard_Safety_Report.pdf` (plus CSV exports).
- Briefly open **System Health** to show real CPU/CUDA device detection, model weights status, frame counts, and SQLite health.

### 7. Codebase, Limitations & Closing (4:10 – 4:45)
- Summarize the modular GitHub structure (`detection/`, `core/`, `dashboard/`, `utils/`, `tests/`) and passing `pytest` suite.
- State honest limitations: experimental prototype, uncalibrated 2D density estimates, optical flow sensitivity to camera shake, and mandatory human-in-the-loop verification.
