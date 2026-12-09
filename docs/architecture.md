# FestivalGuard AI — System Architecture

## 1. Processing Pipeline

```mermaid
flowchart TD
    A[Video Input: MP4/AVI/MOV/MKV, Webcam, RTSP] --> B[OpenCV VideoCapture & Frame Skipping]
    B --> C[Frame Preprocessing & Resize <= 960px]
    C --> D[YOLOv8n + ByteTrack Person & Obstruction Detection]
    D --> E[ZoneManager: Bottom-Center ROI Counting & Est. Density]
    D --> F[PathwayDetector: Walkway Occupancy & Blockage Timer]
    C --> G[YOLOv8n-Pose: Keypoint Skeleton & 5-Cue Fall Logic]
    C --> H[MotionDetector: Farneback Dense Optical Flow]
    D --> I[HeatmapGenerator: Detection Occupancy Accumulation]
    E --> J[RiskEngine: Multi-Signal Risk Scoring]
    F --> J
    G --> J
    H --> J
    J --> K[AlertEngine: Persistence, 10s Cooldown & Snapshots]
    K --> L[(SQLite Database: incidents, metrics, settings, users)]
    I --> M[Annotated Video Frame RGB]
    L --> N[Streamlit Control-Room Dashboard]
    M --> N
    L --> O[ReportLab PDF & CSV Exporter]
```

## 2. Module Responsibilities

- **`detection/video_processor.py`**: Manages `cv2.VideoCapture` lifecycle, non-blocking background worker thread, frame interval skipping, inference timing, and telemetry snapshots.
- **`detection/crowd_detector.py`**: Runs `yolov8n.pt` (COCO class 0 for people + COCO vehicle/chair/baggage classes for obstructions) in a single pass, computes peak/average counts and linear trend.
- **`detection/fall_detector.py`**: Runs `yolov8n-pose.pt` at a configurable reduced interval (`pose_interval`), evaluates 5 geometric/temporal posture cues, and requires persistence (`fall_persistence_sec`) before flagging fall candidates.
- **`detection/pathway_detector.py`**: Evaluates walkway/exit ROIs for sustained occupant count or bounding-box area overlap (`pathway_blockage_duration_sec`, default 5.0s).
- **`detection/motion_detector.py`**: Computes Farneback dense optical flow over downscaled grayscale frames masked to enabled zones, maintaining a rolling baseline to detect elevated movement or crowd surge candidates.
- **`detection/heatmap_generator.py`**: Accumulates real person bounding-box coordinates into a decaying float grid, applies Gaussian blur and `COLORMAP_JET`, and blends onto the display frame.
- **`core/zone_manager.py`**: Stores normalized `[0, 1]` rectangular ROIs, maps bounding-box bottom-centers to zones, estimates density (`count / area_sqm`), and renders zone overlays.
- **`core/risk_engine.py`**: Combines density tiers, pathway status, fall candidates, and optical flow classification into an overall `Low | Moderate | High | Critical` score.
- **`core/alert_engine.py`**: Enforces persistence timers, cooldown deduplication (~10s), open-incident persistence updates, and JPEG snapshot capture.
- **`utils/database.py`**: Thread-safe SQLite manager with WAL mode and parameterized queries.
- **`utils/report_generator.py`**: Generates `FestivalGuard AI — Festival Safety Analysis Report` PDFs via ReportLab and CSV exports.
- **`utils/auth.py`**: Lightweight local session-based authentication using `bcrypt` password hashes in SQLite (MVP local auth, not JWT).
