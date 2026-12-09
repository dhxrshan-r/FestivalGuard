# Video Pipeline

```mermaid
flowchart LR
    S[Source: sample file / upload / webcam / RTSP] --> VAL[Validate source<br/>path traversal + scheme checks]
    VAL --> THR[VideoProcessor thread<br/>VideoCapture read loop]
    THR --> SKIP[Frame interval skipping<br/>live: newest-first effect]
    SKIP --> PSC[process_single_frame]
    PSC --> DET[YOLO detect/track]
    PSC --> POSE[Pose every pose_interval]
    PSC --> MOTION[Farneback flow]
    PSC --> CSR[CSRNet every Nth frame, opt-in]
    PSC --> ANN[Annotate: zones, boxes, pose, heatmap/flow]
    ANN --> SNAP[Latest frame + telemetry snapshot]
    SNAP --> MJPEG[MJPEG stream.mjpg]
    SNAP --> WS[WebSocket telemetry 0.4s]
    PSC --> MET[Persist metric ≤1/s to DB]
```

Sources & safety:
- Sample videos resolved strictly inside `sample_videos/`; uploads written to a
  temp file with extension allow-list (`.mp4/.avi/.mov/.mkv`); RTSP URLs restricted
  to rtsp/rtmp/http/https schemes and their credentials are masked in API/log output.
- Whole videos are never loaded into memory; processing is streaming per-frame.
  Recorded playback supports pause/resume/replay/seek/speed/loop for files.
- Camera registry (`cameras` table): `Online` is set only after
  `/cameras/{id}/test-connection` reads a real frame (6 s probe timeout in a
  daemon thread); start/stop monitoring drives the single engine to that camera.
  One AI stream at a time is a documented CPU-budget limitation — the registry
  and UI switch streams, they do not run simultaneous inference.
- Browser playback of source files transcodes via ffmpeg/OpenCV to H.264 MP4 or
  VP8 WebM when the codec requires it (`api/main.py:_get_browser_playable_video`).
- Failure handling: invalid/missing sources fail start with 400 and set status
  Offline; camera-offline is recorded as a High incident subject to cooldown;
  live sources rely on capture read failure → Offline (auto-reconnect is via
  operator restart / camera re-test; no silent infinite retry loop).
