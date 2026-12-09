"""Tests for RiskEngine, PathwayDetector, FallDetector cues, and MotionDetector."""

from __future__ import annotations

import numpy as np

from core.risk_engine import RiskEngine
from core.zone_manager import ZoneManager
from detection.fall_detector import FallDetector, evaluate_pose_cues
from detection.motion_detector import MotionDetector
from detection.pathway_detector import PathwayDetector


def test_pathway_blockage_timing_and_reset() -> None:
    zm = ZoneManager(
        [
            {
                "name": "Emergency Exit",
                "x1": 0.0,
                "y1": 0.0,
                "x2": 0.5,
                "y2": 1.0,
                "area_sqm": 20.0,
                "is_pathway": True,
                "enabled": True,
            }
        ]
    )
    pd_det = PathwayDetector()
    crowd_in_exit = [
        {"bbox": (40.0, 80.0, 90.0, 200.0), "label": "person"},
        {"bbox": (100.0, 80.0, 150.0, 200.0), "label": "person"},
        {"bbox": (160.0, 80.0, 210.0, 200.0), "label": "person"},
    ]

    r0 = pd_det.evaluate(zm, crowd_in_exit, [], 640, 480, occupancy_count_threshold=3, blockage_duration_sec=5.0, current_time=0.0)
    assert r0["Emergency Exit"]["status"] == "Partially Occupied"

    r5 = pd_det.evaluate(zm, crowd_in_exit, [], 640, 480, occupancy_count_threshold=3, blockage_duration_sec=5.0, current_time=5.2)
    assert r5["Emergency Exit"]["status"] == "Blocked"

    # Obstruction clears -> resets timer and returns Clear
    r_clear = pd_det.evaluate(zm, [], [], 640, 480, occupancy_count_threshold=3, blockage_duration_sec=5.0, current_time=6.0)
    assert r_clear["Emergency Exit"]["status"] == "Clear"
    assert r_clear["Emergency Exit"]["blocked_duration_sec"] == 0.0


def test_fall_candidate_pose_cues_vs_upright() -> None:
    # Upright person keypoints (shoulders above hips, tall bounding box)
    kp_upright = np.zeros((17, 2), dtype=np.float32)
    kp_conf = np.full(17, 0.9, dtype=np.float32)
    kp_upright[5] = [100, 60]
    kp_upright[6] = [130, 60]
    kp_upright[11] = [102, 140]
    kp_upright[12] = [128, 140]
    upright_cues = evaluate_pose_cues((90, 40, 140, 240), kp_upright, kp_conf)
    assert upright_cues["is_lying_candidate"] is False

    # Lying horizontal person (wide bbox, shoulders and hips horizontally aligned)
    kp_lying = np.zeros((17, 2), dtype=np.float32)
    kp_lying[5] = [60, 210]
    kp_lying[6] = [60, 230]
    kp_lying[11] = [160, 215]
    kp_lying[12] = [160, 232]
    lying_cues = evaluate_pose_cues((40, 195, 230, 260), kp_lying, kp_conf)
    assert lying_cues["cue_torso_horizontal"] is True
    assert lying_cues["cue_bbox_horizontal"] is True
    assert lying_cues["is_lying_candidate"] is True


def test_motion_detector_threshold_spike() -> None:
    md = MotionDetector(baseline_window=10, analysis_width=160)
    static_frame = np.zeros((120, 160, 3), dtype=np.uint8)
    # Build calm rolling baseline
    for t in range(8):
        res = md.analyze(static_frame, sensitivity=2.0, persistence_sec=1.5, current_time=float(t))
        assert res["classification"] == "Normal Movement"

    # Inject a textured moving pattern across consecutive frames (6px shift/frame)
    rng = np.random.default_rng(42)
    base_texture = rng.integers(40, 240, size=(120, 160, 3), dtype=np.uint8)
    for idx in range(1, 5):
        shifted = np.roll(base_texture, shift=idx * 6, axis=1)
        res_spike = md.analyze(
            shifted,
            sensitivity=1.5,
            persistence_sec=0.3,
            high_pixel_ratio_threshold=0.05,
            current_time=10.0 + idx * 0.2,
        )
    assert res_spike["intensity"] > 0.5

    # Ensure RiskEngine escalates appropriately
    risk = RiskEngine.assess(
        zone_stats={"ZoneA": {"density_level": "Low", "estimated_density": 0.4}},
        pathway_results={"Main Walkway": {"status": "Blocked"}},
        fall_results=[{"label": "Possible Fall", "confirmed_candidate": True, "track_id": 1}],
        motion_result={"classification": "Possible Crowd Surge"},
    )
    assert risk["risk_level"] == "Critical"
    assert risk["blocked_pathways"] == 1
    assert risk["suspected_falls"] == 1


def test_lying_person_fallback_from_person_detections() -> None:
    # Strongly horizontal bbox without pose keypoints still qualifies as a lying candidate
    no_kp_flat = evaluate_pose_cues((140.0, 320.0, 320.0, 375.0), None, None)
    assert no_kp_flat["is_lying_candidate"] is True

    # Slightly wide bbox without keypoints should not trigger alone
    no_kp_mild = evaluate_pose_cues((100.0, 100.0, 230.0, 200.0), None, None)
    assert no_kp_mild["is_lying_candidate"] is False

    class _EmptyPoseModel:
        def track(self, *args: object, **kwargs: object) -> list[object]:
            return []

        def predict(self, *args: object, **kwargs: object) -> list[object]:
            return []

    fd = FallDetector()
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    person_dets = [{"track_id": 5, "bbox": (140.0, 320.0, 320.0, 375.0), "conf": 0.32}]

    res0 = fd.detect(
        pose_model=_EmptyPoseModel(),
        frame_bgr=frame,
        persistence_sec=2.5,
        run_inference=True,
        current_time=0.0,
        person_detections=person_dets,
    )
    assert len(res0) == 1
    assert res0[0]["track_id"] == 5
    assert res0[0]["label"] == "Posture Monitoring"
    assert res0[0]["confirmed_candidate"] is False

    res_confirmed = fd.detect(
        pose_model=_EmptyPoseModel(),
        frame_bgr=frame,
        persistence_sec=2.5,
        run_inference=True,
        current_time=2.6,
        person_detections=person_dets,
    )
    assert len(res_confirmed) == 1
    assert res_confirmed[0]["label"] == "Sustained Lying Posture"
    assert res_confirmed[0]["confirmed_candidate"] is True

    risk = RiskEngine.assess(zone_stats={}, fall_results=res_confirmed)
    assert risk["risk_level"] == "Critical"
    assert risk["risk_score"] >= 90
    assert risk["suspected_falls"] == 1
