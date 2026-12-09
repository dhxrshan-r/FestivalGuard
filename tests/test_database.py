"""Tests for SQLite DatabaseManager, PDF/CSV report generation, and video integration."""

from __future__ import annotations

from pathlib import Path
import cv2
import numpy as np

from core.model_manager import ModelManager
from detection.video_processor import VideoProcessor
from utils.database import DatabaseManager
from utils.report_generator import (
    generate_incidents_csv,
    generate_metrics_csv,
    generate_safety_report_pdf,
)


def test_database_incident_lifecycle_and_persistence(tmp_path: Path) -> None:
    db_file = tmp_path / "fg_test.db"
    db = DatabaseManager(db_file)
    assert db.is_healthy() is True

    inc_id = db.insert_incident(
        incident_type="Pathway Blockage",
        severity="High",
        camera_name="Gate Cam",
        zone_name="Emergency Exit",
        description="Exit partially blocked by bicycle.",
        recommended_action="Inspect pathway.",
        video_timestamp="00:12",
        created_at="2026-12-08 12:00:00",
    )
    assert db.acknowledge_incident(inc_id) is True
    assert db.assign_incident(inc_id, "volunteer_01") is True
    assert db.resolve_incident(inc_id, "Obstruction removed.") is True
    db.close()

    # Re-open database to verify persistence across restarts
    db2 = DatabaseManager(db_file)
    fetched = db2.get_incident(inc_id)
    assert fetched is not None
    assert fetched["status"] == "Resolved"
    assert fetched["assigned_to"] == "volunteer_01"
    assert fetched["resolution_notes"] == "Obstruction removed."
    resp = db2.calculate_response_times()
    assert resp["resolved_count"] == 1
    db2.close()


def test_pdf_and_csv_report_generation(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "fg_report.db")
    db.insert_metric("Cam 01", 12, 0.8, 0.45, "Low", 6.5)
    db.insert_incident(
        incident_type="Overcrowding",
        severity="High",
        camera_name="Cam 01",
        zone_name="Stage Front",
        description="High crowd density observed.",
        recommended_action="Deploy marshals.",
    )
    metrics = db.get_metrics()
    incidents = db.get_incidents()
    resp = db.calculate_response_times()

    pdf_out = tmp_path / "report.pdf"
    pdf_bytes = generate_safety_report_pdf(
        event_name="Music & Cultural Festival <2026>",
        camera_name="Cam 01 & Gate",
        monitoring_duration_str="00:25",
        total_processed_frames=50,
        metrics=metrics,
        incidents=incidents,
        response_times=resp,
        output_path=pdf_out,
    )
    assert pdf_bytes.startswith(b"%PDF")
    assert pdf_out.exists()
    assert b"Overcrowding" in generate_incidents_csv(incidents)
    assert b"Cam 01" in generate_metrics_csv(metrics)
    db.close()


def test_real_yolo_video_frame_integration(tmp_path: Path) -> None:
    """Integration test using real Ultralytics asset image encoded as MP4 footage."""
    import ultralytics

    asset_img_path = Path(ultralytics.__file__).resolve().parent / "assets" / "bus.jpg"
    assert asset_img_path.exists(), "Ultralytics sample bus.jpg asset not found"

    img = cv2.imread(str(asset_img_path))
    assert img is not None

    # Create a short 10-frame MP4 video panning slightly so optical flow & YOLO both run
    video_path = tmp_path / "real_people_clip.mp4"
    h, w = 480, 640
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(video_path), fourcc, 10.0, (w, h))
    resized = cv2.resize(img, (w + 40, h))
    for i in range(10):
        crop = resized[:, i * 3 : i * 3 + w]
        writer.write(crop)
    writer.release()

    db = DatabaseManager(tmp_path / "integ.db")
    mm = ModelManager()
    det_model = mm.load_detection_model()
    pose_model = mm.load_pose_model()
    assert det_model is not None

    processor = VideoProcessor(db=db, model_manager=mm)
    cap = cv2.VideoCapture(str(video_path))
    assert cap.isOpened()

    detected_people = []
    for idx in range(4):
        ret, frame = cap.read()
        assert ret
        tel = processor.process_single_frame(
            frame_bgr=frame,
            det_model=det_model,
            pose_model=pose_model,
            video_timestamp=f"00:0{idx}",
            logic_time=float(idx),
            persist_metric=True,
        )
        detected_people.append(tel["people_count"])
    cap.release()

    assert max(detected_people) >= 1, "YOLOv8n should detect real people in bus.jpg frames"
    assert len(db.get_metrics()) >= 1
    db.close()
