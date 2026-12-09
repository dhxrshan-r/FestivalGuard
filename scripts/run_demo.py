"""End-to-end demonstration runner against a REAL video file.

Processes a video frame-by-frame through VideoProcessor.process_single_frame
(real YOLO detection/tracking, zones, pathway, pose, optical flow, risk and
alert engines) and prints measured per-frame results. Expected scenario labels
are never used as inputs — inference sees frames only.

Incidents from the demo run are written to an isolated demo database
(outputs/demo/demo_run.db) so the operator database is not polluted; delete
that file to rerun clean.

Usage:
    .\\.venv\\Scripts\\python.exe scripts/run_demo.py [--video sample_videos/demo_festival_clip.mp4]
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", default="sample_videos/demo_festival_clip.mp4")
    parser.add_argument("--max-frames", type=int, default=0, help="0 = whole clip")
    args = parser.parse_args()

    from core.model_manager import ModelManager
    from detection.video_processor import VideoProcessor
    from utils.database import DatabaseManager

    clip = Path(args.video)
    if not clip.exists():
        print(f"Video not found: {clip}", file=sys.stderr)
        return 1

    demo_db_path = Path("outputs/demo/demo_run.db")
    demo_db_path.parent.mkdir(parents=True, exist_ok=True)
    db = DatabaseManager(demo_db_path)
    mm = ModelManager()
    zones = db.load_zones()
    proc = VideoProcessor(db=db, model_manager=mm, settings=db.load_all_settings(), zones=zones)
    det_model = mm.load_detection_model()
    pose_model = mm.load_pose_model()
    print(f"Device: {mm.device} | detection loaded={det_model is not None} pose loaded={pose_model is not None}")

    cap = cv2.VideoCapture(str(clip))
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
    frame_idx = 0
    latencies: list[float] = []
    total_alert_incidents = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if args.max_frames and frame_idx >= args.max_frames:
                break
            logic_t = frame_idx / fps
            video_ts = f"{int(logic_t // 60):02d}:{int(logic_t % 60):02d}"
            t0 = time.perf_counter()
            tel = proc.process_single_frame(
                frame, det_model=det_model, pose_model=pose_model,
                video_timestamp=video_ts, logic_time=logic_t, persist_metric=False,
            )
            latencies.append((time.perf_counter() - t0) * 1000.0)
            frame_idx += 1
            if frame_idx % 12 == 0 or tel["people_count"] > 0:
                print(
                    f"f{frame_idx:4d} t={video_ts} people={tel['people_count']} "
                    f"unique={tel.get('unique_tracked_count')} entries={tel.get('entry_count')} "
                    f"exits={tel.get('exit_count')} risk={tel['risk']['risk_level']} "
                    f"motion={tel['motion_result'].get('classification')} "
                    f"latency={latencies[-1]:.0f}ms"
                )
            snap = proc.get_snapshot()
            total_alert_incidents = max(total_alert_incidents, len(snap.get("recent_alerts", [])))
    finally:
        cap.release()
        proc.reset()
        incidents = db.get_incidents(limit=100)
        db.close()

    print(f"\nProcessed {frame_idx} frames in {sum(latencies)/1000:.1f}s "
          f"(mean {sum(latencies)/max(1,len(latencies)):.0f} ms/frame)")
    print(f"Incidents recorded in demo DB ({demo_db_path}): {len(incidents)}")
    for inc in incidents[:10]:
        print(f"  {inc['id']} {inc['incident_type']} [{inc['severity']}] {inc['zone_name']} — {inc['description'][:120]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
