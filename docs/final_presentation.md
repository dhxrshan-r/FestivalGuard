# FestivalGuard AI — Final Presentation Slide Deck

> **Tip:** Open [`docs/presentation.html`](presentation.html) in any browser and press `Ctrl+P` → **Save as PDF** (Landscape) for ready-to-present slides.

---

## Slide 1: Title
- **AI-Powered Festival Safety Monitor (FestivalGuard AI)**
- Real-Time Crowd Safety Analytics, Multi-Hazard Detection & Incident Response Platform
- Stack: FastAPI · SQLAlchemy + Alembic · YOLOv8 / OpenCV · React 18 + MUI 6

## Slide 2: Problem Statement
- Large public gatherings face high-consequence hazards: stage/gate overcrowding, blocked emergency exits, medical falls, sudden crowd surges, counter-flow, and gate bottlenecks.
- Manual CCTV monitoring suffers from operator fatigue and delayed escalation.
- Need: early, prioritized, **privacy-preserving** warnings with human confirmation.

## Slide 3: Objectives & Design Principles
- **CPU-First Concurrency:** Runs on 8 GB RAM laptops via background worker thread, frame skipping, pose intervals, and `416px` inference.
- **Privacy by Design:** No facial recognition, no PII storage, anonymous transient ByteTrack IDs.
- **Human-in-the-Loop Safety:** All detections surface as *potential* events; zero automatic gate/siren actuation.

## Slide 4: End-to-End Runtime Architecture
`Video Source -> VideoProcessor Thread (skip + resize) -> [YOLOv8n+ByteTrack | Polygon Zones | Pathway | YOLOv8n-Pose Fall | Farneback Optical Flow] -> RiskEngine -> AlertEngine (Persistence + Cooldown + Snapshot + Clip) -> SQLAlchemy DB -> FastAPI (WS/MJPEG/Prometheus) -> React Control Room`

## Slide 5: AI Safety Modules
1. **Crowd Counting & Tracking:** YOLOv8n + ByteTrack (`entry_count`, `exit_count`, trend slope).
2. **Zone Density:** Rectangle & Polygon ROI point-in-polygon with `people/m²` tiers (`Low`, `Moderate`, `High`, `Critical`).
3. **Pathway & Emergency Exits:** Occupancy/object overlap + persistence timer.
4. **Fall / Lying Posture:** YOLOv8n-Pose 5-cue geometry + `2.5s` persistence.
5. **Optical Flow Motion:** Surges vs rolling baseline, counter-flow vs expected angle, gate bottlenecks.

## Slide 6: Alerting, Evidence & Incident Workflow
- **Anti-Spam Controls:** Condition persistence timers + `10s` cooldown + `(incident_type, zone_name)` deduplication.
- **Evidence Attached:** Annotated JPEG snapshot **and** rolling pre-alert MP4 clip.
- **Lifecycle:** `Open -> Acknowledged -> Assigned -> In Progress -> Resolved / Closed / Dismissed`.
- **Channels:** In-app WebSocket + audio chime toggle, SMTP Email, Webhook (Siren/Slack), Twilio SMS/WhatsApp.

## Slide 7: Security & Database Modernization
- **Auth:** Argon2id password hashing (legacy bcrypt compatible), HS256 JWT with `jti` logout revocation, refresh-token rotation + reuse detection, DB-backed login lockout, RBAC (`Admin`, `Operator`, `Volunteer`).
- **Database (Option B):** Portable SQLAlchemy 2.0 + Alembic additive migrations (`SQLite` local dev, `PostgreSQL` via `DATABASE_URL`) preserving all pre-existing records.

## Slide 8: Control-Room Web Platform (React + MUI)
- 10 role-filtered views: Overview, Live Monitoring, Camera Management (+ Multi-Stream Pool), Venue Map & Polygon Editor, Incident Management (Snapshots + Video Clips), Analytics & PDF Reports, Datasets & Models, Settings & Admin, Audit Logs, System Health.

## Slide 9: Engineering Workflow (Milestones M0–M9)
- **M0 Audit:** Verified baseline (`21` tests), preserved existing SQLite data (`data/festivalguard_pre_m1_backup.db`).
- **M1–M3:** SQLAlchemy/Alembic, Auth hardening, Camera registry + Polygon zones.
- **M4–M6:** Counter-flow, bottleneck, CSRNet runtime, Incident lifecycle, React UI.
- **M7–M9+:** Analytics/Registry APIs, evaluation benchmarks, alert clips, multi-stream pool, audio cues, CI/CD, Prometheus `/metrics`.

## Slide 10: Measured Benchmarks & Verification
- **Pipeline Latency (CPU):** `117.8 ms/frame` (~8.5 FPS, pose off); `191 ms/frame` (pose on, 96-frame demo clip emitting 4 incidents in isolated DB).
- **CSRNet Evaluation (`n=32` ShanghaiTech):** `MAE 320.85`, `RMSE 492.41` -> honestly documented & disabled by default pending GPU retraining.
- **Automated Checks:** `pytest` suite, `ruff` (F/E9), `npm test`, `npm run build`, `verify_project.py` exit `0`.

## Slide 11: Honest Limitations & Future Roadmap
- GPU retraining of CSRNet (`notebooks/` + Colab guide + `scripts/export_onnx.py`).
- Human-annotated scenario clips (night/rain/smoke) for event-level Precision/Recall.
- Live PostgreSQL, RTSP/drone hardware, and cloud deployment (`docker-compose.yml` + `deploy/nginx.conf` + `deploy/prometheus.yml` ready).

## Slide 12: Live Demo & Q&A
- Live walkthrough: Camera Pool -> Polygon Zones -> Live Monitoring -> Alert Snapshot & Clip -> PDF Safety Report.
