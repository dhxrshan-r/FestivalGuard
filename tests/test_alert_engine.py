"""Tests for AlertEngine persistence, cooldown, and deduplication."""

from __future__ import annotations

from pathlib import Path
import numpy as np

from core.alert_engine import AlertEngine
from utils.database import DatabaseManager


def _make_zone_stats(level: str, count: int, density: float) -> dict:
    return {
        "Stage Front": {
            "zone": "Stage Front",
            "count": count,
            "area_sqm": 10.0,
            "estimated_density": density,
            "density_level": level,
            "is_pathway": False,
        }
    }


def test_overcrowding_persistence_and_cooldown(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "test_alerts.db")
    engine = AlertEngine(db=db, cooldown_sec=10.0)
    frame = np.zeros((120, 160, 3), dtype=np.uint8)
    empty_motion = {"intensity": 0.2, "baseline": 0.2, "alert_triggered": False}

    # t=0.0: condition starts, should NOT alert yet (persistence = 3.0s)
    alerts_0 = engine.process_frame_events(
        camera_name="Cam1",
        annotated_frame=frame,
        zone_stats=_make_zone_stats("High", 25, 2.5),
        pathway_results={},
        fall_results=[],
        motion_result=empty_motion,
        overcrowding_persistence_sec=3.0,
        video_timestamp="00:00",
        current_time=0.0,
    )
    assert alerts_0 == []

    # t=2.0: still below 3.0s persistence
    alerts_2 = engine.process_frame_events(
        camera_name="Cam1",
        annotated_frame=frame,
        zone_stats=_make_zone_stats("High", 26, 2.6),
        pathway_results={},
        fall_results=[],
        motion_result=empty_motion,
        overcrowding_persistence_sec=3.0,
        video_timestamp="00:02",
        current_time=2.0,
    )
    assert alerts_2 == []

    # t=3.2: exceeds persistence -> triggers 1 alert
    alerts_3 = engine.process_frame_events(
        camera_name="Cam1",
        annotated_frame=frame,
        zone_stats=_make_zone_stats("High", 28, 2.8),
        pathway_results={},
        fall_results=[],
        motion_result=empty_motion,
        overcrowding_persistence_sec=3.0,
        video_timestamp="00:03",
        current_time=3.2,
    )
    assert len(alerts_3) == 1
    assert alerts_3[0]["incident_type"] == "Overcrowding"
    assert alerts_3[0]["severity"] == "High"

    # t=5.0: within cooldown -> no duplicate incident created
    alerts_5 = engine.process_frame_events(
        camera_name="Cam1",
        annotated_frame=frame,
        zone_stats=_make_zone_stats("High", 30, 3.0),
        pathway_results={},
        fall_results=[],
        motion_result=empty_motion,
        overcrowding_persistence_sec=3.0,
        video_timestamp="00:05",
        current_time=5.0,
    )
    assert alerts_5 == []
    assert len(db.get_incidents()) == 1

    # Resolve incident and advance beyond cooldown -> new incident allowed
    db.resolve_incident(alerts_3[0]["id"], "Cleared")
    alerts_15 = engine.process_frame_events(
        camera_name="Cam1",
        annotated_frame=frame,
        zone_stats=_make_zone_stats("Critical", 45, 4.5),
        pathway_results={},
        fall_results=[],
        motion_result=empty_motion,
        overcrowding_persistence_sec=3.0,
        video_timestamp="00:15",
        current_time=15.0,
    )
    assert len(alerts_15) == 1
    assert alerts_15[0]["incident_type"] == "Critical Crowd Density"
    db.close()


def test_all_incident_types_in_alert_engine(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "test_all_alerts.db")
    engine = AlertEngine(db=db, cooldown_sec=10.0)
    frame = np.zeros((120, 160, 3), dtype=np.uint8)

    alerts = engine.process_frame_events(
        camera_name="Cam1",
        annotated_frame=frame,
        zone_stats={},
        pathway_results={
            "Emergency Exit": {
                "zone": "Emergency Exit",
                "status": "Blocked",
                "occupant_count": 4,
                "overlap_ratio": 0.35,
                "blocked_duration_sec": 5.5,
                "obstructions": ["bicycle"],
            }
        },
        fall_results=[
            {
                "track_id": 7,
                "zone_name": "Stage Front",
                "label": "Possible Fall",
                "confirmed_candidate": True,
                "torso_angle_deg": 78.0,
                "aspect_ratio": 1.6,
                "duration_sec": 2.8,
            }
        ],
        motion_result={
            "intensity": 4.2,
            "baseline": 0.8,
            "high_motion_ratio": 0.32,
            "dominant_angle_deg": 90.0,
            "classification": "Possible Crowd Surge",
            "alert_triggered": True,
            "zone_name": "Main Walkway",
        },
        video_timestamp="00:10",
        current_time=10.0,
    )
    types = {a["incident_type"] for a in alerts}
    assert types == {"Pathway Blockage", "Possible Fall", "Sudden Crowd Movement"}
    assert all(a["snapshot_path"] for a in alerts)

    offline = engine.record_camera_offline("Cam1", "Stream lost", now=12.0)
    assert offline is not None
    assert offline["incident_type"] == "Camera Offline"
    db.close()
