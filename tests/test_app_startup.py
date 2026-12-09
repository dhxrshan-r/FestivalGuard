"""End-to-end VideoProcessor background worker and dashboard module import/startup tests."""

from __future__ import annotations

import time
from pathlib import Path

import cv2
import ultralytics

import config  # noqa: F401 - ensures YOLO_CONFIG_DIR is configured
from core.model_manager import ModelManager
from detection.video_processor import VideoProcessor
from utils.database import DatabaseManager


def test_background_video_worker_lifecycle(tmp_path: Path) -> None:
    """Verify non-blocking background worker processes an MP4 clip and releases capture."""
    asset_img = Path(ultralytics.__file__).resolve().parent / "assets" / "bus.jpg"
    img = cv2.imread(str(asset_img))
    assert img is not None

    clip_path = tmp_path / "worker_test.mp4"
    writer = cv2.VideoWriter(
        str(clip_path), cv2.VideoWriter_fourcc(*"mp4v"), 10.0, (640, 480)
    )
    resized = cv2.resize(img, (640, 480))
    for _ in range(8):
        writer.write(resized)
    writer.release()

    db = DatabaseManager(tmp_path / "worker.db")
    mm = ModelManager()
    processor = VideoProcessor(db=db, model_manager=mm)
    processor.settings["frame_interval"] = 2
    processor.settings["enable_fall"] = False  # Speed up unit check

    ok, msg = processor.start(str(clip_path), "worker_test.mp4", is_live=False)
    assert ok is True, msg

    deadline = time.monotonic() + 25.0
    while time.monotonic() < deadline:
        snap = processor.get_snapshot()
        if snap["status"] == "Completed" or snap["processed_frames"] >= 2:
            break
        time.sleep(0.25)

    snap = processor.get_snapshot()
    assert snap["processed_frames"] >= 1
    assert snap["frame_rgb"] is not None
    assert snap["telemetry"]["people_count"] >= 1

    processor.stop()
    assert processor.is_running is False

    # Invalid source should fail gracefully with Offline status
    ok_bad, err_bad = processor.start(str(tmp_path / "missing.mp4"), "missing.mp4", is_live=False)
    assert ok_bad is False
    assert "not found" in err_bad.lower()
    db.close()


def test_app_and_dashboard_modules_import() -> None:
    """Verify app.py and all dashboard modules compile and import cleanly."""
    import app
    import dashboard.analytics
    import dashboard.incidents
    import dashboard.live_monitoring
    import dashboard.overview
    import dashboard.settings
    import dashboard.styles
    import dashboard.system_health

    assert callable(app.main)
    assert callable(dashboard.overview.render_overview_page)
    assert callable(dashboard.live_monitoring.render_live_monitoring_page)
    assert callable(dashboard.incidents.render_incidents_page)
    assert callable(dashboard.analytics.render_analytics_page)
    assert callable(dashboard.settings.render_settings_page)
    assert callable(dashboard.system_health.render_system_health_page)
