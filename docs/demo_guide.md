# Demo Guide (measured walkthrough — run it, don't trust screenshots)

## 60-second CLI demo (isolated demo DB, real inference)
```powershell
.\.venv\Scripts\python.exe scripts\run_demo.py
```
Measured 2026-12-09 on `sample_videos/demo_festival_clip.mp4` (96 frames, CPU):
2–3 visible people/frame, 191 ms/frame mean (pose on). With the *default* zones
(not calibrated to this clip) it emitted potential pathway/emergency-exit and
counter-flow incidents — treat them as pipeline evidence, not ground truth about
the clip. Incidents land in `outputs/demo/demo_run.db` (delete to rerun clean).

## Web demo
1. `.\scripts\setup.ps1` once, then create the first Admin:
   `.\.venv\Scripts\python.exe scripts\create_admin.py`
2. `.\scripts\start_system.ps1` → open http://127.0.0.1:8000
3. Sign in. **Live Monitoring** → source *Sample Video* → `demo_festival_clip.mp4` → **Start**.
   Watch real boxes/track IDs, zone counts, pathway/fall/motion panels, alert feed.
   Toggles (Admin-configured settings persist server-side): Crowd, ByteTrack, Pose Fall,
   Pathway, Optical Flow, Heatmap, CSRNet Dense (experimental; off by default).
4. **Venue Map & Zones**: draw a polygon per zone on the map (Draw Polygon → click
   points), set Zone Type / Expected Direction / Max People, Save Zones.
5. **Incident Management**: Acknowledge → Assign (volunteer username) → In Progress →
   Resolve with notes, or Dismiss false positives with a reason.
6. **Analytics & Reports**: download the PDF safety report / CSVs (operator+).
7. **Camera Management**: register the demo clip as a camera, Test Connection
   (Online only after a verified frame), Monitor/Stop switch the live engine.
8. **Dataset/Model Management**: live disk registries (716 ShanghaiTech pairs;
   yolov8n/pose/CSRNet files). CSRNet accuracy: see `model_evaluation.md` first.

## Evaluation
```powershell
.\.venv\Scripts\python.exe scripts\evaluate_models.py --max-samples 32
.\scripts\verify_project.ps1 -BuildFrontend
```

Talking points to state honestly: CPU latency ~0.12–0.19 s/frame processing
(persistence windows add seconds by design); CSRNet checkpoint is weak
(MAE 320.9); one AI stream at a time; all alerts are potential events needing
human confirmation; Streamlit app is a frozen legacy fallback.
