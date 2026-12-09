# System Architecture

```mermaid
flowchart LR
    V[Video: file / upload / webcam / RTSP] --> VP[VideoProcessor worker thread<br/>bounded by frame skipping]
    VP --> CD[CrowdDetector<br/>YOLOv8n + ByteTrack]
    VP --> FD[FallDetector<br/>YOLOv8n-Pose cues]
    VP --> MD[MotionDetector<br/>Farneback optical flow]
    VP --> CS[CSRNetDetector optional<br/>dense estimate, opt-in]
    CD --> ZM[ZoneManager<br/>rect/polygon membership, density]
    CD --> PD[PathwayDetector<br/>occupancy + persistence]
    VP --> RE[RiskEngine]
    ZM --> RE
    PD --> RE
    FD --> RE
    MD --> RE
    RE --> AE[AlertEngine<br/>persistence, cooldown, dedup, snapshots]
    AE --> DB[(SQLAlchemy DB<br/>SQLite dev / PostgreSQL prod)]
    AE --> NT[Notifier<br/>SMTP / webhook / Twilio, env-only secrets]
    VP -->|"MJPEG + WS telemetry"| API[FastAPI api/main.py]
    DB --> API
    API --> UI[React + MUI control room]
    DB --> PDF[ReportLab PDF / CSV]
    LEG[Legacy Streamlit app.py + dashboard/<br/>FROZEN, shares core+detection] -.-> DB
```

Design invariants: inference never runs inside FastAPI handlers (worker thread);
one active AI stream at a time on the 8 GB CPU budget (camera registry supports
many registered cameras, monitoring switches the single engine); every alert is a
*potential* event requiring human confirmation; no face recognition/identification.

Modules: `api/` (HTTP/WS/auth), `core/` (model manager, zones, risk, alerts,
notifier), `detection/` (crowd, fall, motion, pathway, heatmap, CSRNet, video
processor), `db/` (models/session), `utils/` (DatabaseManager compat layer, auth,
reports), `frontend/src/` (pages), `scripts/` (ops/eval/demo).
