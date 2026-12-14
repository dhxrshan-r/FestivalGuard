# FestivalGuard AI — 3–5 Minute Demonstration Script (React + FastAPI)

**Presenter:** Dharshan R.  
**Target Duration:** 3 to 5 minutes

---

### 1. Project Introduction & Login (0:00 – 0:30)
- Introduce **FestivalGuard AI — AI-Powered Festival Safety Monitor**: a CPU-first real-time crowd safety platform built with **FastAPI**, **SQLAlchemy + Alembic**, **YOLOv8 / OpenCV**, and **React + Material UI**.
- Log in to the control room (Argon2id + HS256 JWT + refresh rotation + RBAC) and point out the navy sidebar whose links dynamically adapt to role permissions (`Admin`, `Control Room Operator`, `Field Volunteer`), plus the mute/unmute **Alert Audio Cue** toggle in the top bar.

### 2. Camera Management, Multi-Stream Pool & Polygon Zones (0:30 – 1:15)
- Open **Camera Management**: register or inspect sources (`Sample Video`, `Local Webcam`, `RTSP / IP Camera URL`, `Uploaded Video`), click **Test** to verify a real frame before marking a camera `Online`, and demonstrate launching up to 2 isolated concurrent workers in the **Multi-Camera Stream Pool**.
- Open **Venue Map & Zones**: demonstrate both rectangular and **Polygon ROI** drawing on the venue map, zone types (`entry_gate`, `walkway`, `stage_front`, `emergency_route`), physical area (`m²`) for estimated `people/m²` density, and expected flow direction for counter-flow detection.

### 3. Live Monitoring & AI Inference Pipeline (1:15 – 2:35)
- Open **Live Monitoring**: select `demo_festival_clip.mp4` (or upload a crowd clip) and click **Start Monitoring**.
- Walk through the non-blocking background `VideoProcessor` pipeline:
  - **YOLOv8n + ByteTrack**: anonymous transient track IDs, visible count, peak/average count, trend slope, and entry/exit counts (zero facial recognition).
  - **Pathway Blockage & Emergency Exit Escalation**: time-based persistence checks (`pathway_blockage_duration_sec`).
  - **YOLOv8n-Pose Fall Detection**: 5-cue geometric + temporal persistence filter (`fall_persistence_sec`).
  - **Farneback Optical Flow**: sudden movement surges, counter-flow vs configured expected direction, and gate bottlenecks.
  - **Occupancy Heatmap**: toggle the detection-based occupancy overlay on/off.

### 4. Incident Management with Snapshots & Video Clips (2:35 – 3:30)
- Open **Incident Management**: show persisted incidents with **captured JPEG snapshots**, **short rolling MP4 alert clips** (`<video>` playback), severity badges, and recommended actions.
- Demonstrate the human-in-the-loop workflow: **Acknowledge** → **Assign** → **Mark In Progress** → **Resolve** (or **Dismiss** false positives with a reason), and highlight the calculated average acknowledgement and resolution times.

### 5. Analytics, Registries, Audit & System Health (3:30 – 4:30)
- Open **Analytics & Reports**: apply date/severity/zone filters and download the **ReportLab PDF Safety Report** plus CSV exports.
- Briefly show **Datasets & Models** (live disk inventory of 716 ShanghaiTech pairs and 4 weight files), **Audit Logs**, and **System Health** (CPU/RAM telemetry, DB health, and `/metrics` Prometheus readiness).
- Close by summarizing verified testing (`pytest`, `ruff`, frontend `npm test` + `npm run build`, `scripts/verify_project.py`) and honest engineering boundaries (CSRNet disabled by default pending GPU retraining, live PostgreSQL/RTSP hardware pending external setup).
