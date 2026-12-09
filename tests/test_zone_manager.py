"""Tests for ZoneManager, point-in-zone, density calculation, and classification."""

from __future__ import annotations

from core.zone_manager import (
    Zone,
    ZoneManager,
    classify_density,
    get_bottom_center_norm,
    is_point_in_zone,
)


def test_bottom_center_and_point_in_zone() -> None:
    zone = Zone(
        name="Entry Gate",
        x1=0.0,
        y1=0.0,
        x2=0.5,
        y2=0.5,
        area_sqm=10.0,
        is_pathway=False,
        enabled=True,
    )
    # Person bbox inside top-left quadrant (bottom-center = (0.25, 0.40))
    bx, by = get_bottom_center_norm((100.0, 50.0, 200.0, 160.0), 600, 400)
    assert abs(bx - 0.25) < 1e-6
    assert abs(by - 0.40) < 1e-6
    assert is_point_in_zone(bx, by, zone) is True

    # Person bbox outside zone (bottom-center = (0.75, 0.80))
    ox, oy = get_bottom_center_norm((400.0, 200.0, 500.0, 320.0), 600, 400)
    assert is_point_in_zone(ox, oy, zone) is False


def test_density_calculation_and_thresholds() -> None:
    thresholds = {"low_max": 1.0, "moderate_max": 2.0, "high_max": 4.0}
    assert classify_density(None, thresholds) == "Unconfigured"
    assert classify_density(0.5, thresholds) == "Low"
    assert classify_density(1.0, thresholds) == "Moderate"
    assert classify_density(1.99, thresholds) == "Moderate"
    assert classify_density(2.0, thresholds) == "High"
    assert classify_density(3.9, thresholds) == "High"
    assert classify_density(4.0, thresholds) == "Critical"


def test_zone_manager_person_counting() -> None:
    zones = [
        {
            "name": "Stage Front",
            "x1": 0.1,
            "y1": 0.1,
            "x2": 0.9,
            "y2": 0.9,
            "area_sqm": 2.0,
            "is_pathway": False,
            "enabled": True,
        },
        {
            "name": "Unconfigured Zone",
            "x1": 0.0,
            "y1": 0.0,
            "x2": 1.0,
            "y2": 1.0,
            "area_sqm": 0.0,
            "is_pathway": False,
            "enabled": True,
        },
    ]
    zm = ZoneManager(zones)
    detections = [
        {"bbox": (100.0, 100.0, 140.0, 200.0), "track_id": 1},
        {"bbox": (200.0, 120.0, 250.0, 220.0), "track_id": 2},
        {"bbox": (300.0, 150.0, 340.0, 240.0), "track_id": 3},
        {"bbox": (400.0, 180.0, 450.0, 280.0), "track_id": 4},
    ]
    stats = zm.analyze_zones(detections, frame_width=640, frame_height=480)
    assert stats["Stage Front"]["count"] == 4
    assert stats["Stage Front"]["estimated_density"] == 2.0
    assert stats["Stage Front"]["density_level"] == "High"

    assert stats["Unconfigured Zone"]["count"] == 4
    assert stats["Unconfigured Zone"]["estimated_density"] is None
    assert stats["Unconfigured Zone"]["density_level"] == "Unconfigured"
