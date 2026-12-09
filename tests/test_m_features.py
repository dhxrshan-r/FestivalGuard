"""Tests for M1-M7 additions: DB URLs, auth hardening, polygon zones, cameras,
counter-flow/bottleneck, CSRNet, analytics/dataset/model registries."""

from __future__ import annotations

from pathlib import Path

import bcrypt
import numpy as np
import pytest
from fastapi.testclient import TestClient

from api.main import create_app
from core.alert_engine import AlertEngine
from core.model_manager import ModelManager
from core.zone_manager import Zone, ZoneManager, is_point_in_zone
from db.session import normalize_database_url, resolve_database_url
from detection.csrnet_detector import CSRNetDetector
from detection.motion_detector import MotionDetector
from detection.video_processor import VideoProcessor
from utils.auth import (
    authenticate_user,
    hash_password,
    lockout_remaining_seconds,
    record_failed_login,
    verify_password,
)
from utils.database import DatabaseManager


def _make_client(tmp_path: Path, monkeypatch) -> tuple[TestClient, DatabaseManager]:
    for var in (
        "FESTIVALGUARD_ADMIN_USER", "FESTIVALGUARD_ADMIN_PASSWORD",
        "FESTIVALGUARD_OPERATOR_USER", "FESTIVALGUARD_OPERATOR_PASSWORD",
        "FESTIVALGUARD_VOLUNTEER_USER", "FESTIVALGUARD_VOLUNTEER_PASSWORD",
    ):
        monkeypatch.delenv(var, raising=False)
    db = DatabaseManager(tmp_path / "mfeat.db")
    mm = ModelManager()
    proc = VideoProcessor(db=db, model_manager=mm)
    app = create_app(db=db, model_manager=mm, processor=proc)
    return TestClient(app), db


def _admin_headers(client: TestClient) -> dict:
    boot = client.post(
        "/api/auth/bootstrap-admin",
        json={"username": "admin1", "password": "strongpassword"},
    )
    assert boot.status_code == 200, boot.text
    return {"Authorization": f"Bearer {boot.json()['access_token']}"}


# ---------------------------------------------------------------- DATABASE_URL
def test_database_url_resolution(tmp_path: Path) -> None:
    url = resolve_database_url(tmp_path / "x.db")
    assert url.startswith("sqlite:///")
    assert normalize_database_url("postgres://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalize_database_url("postgresql://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    db = DatabaseManager(database_url=f"sqlite:///{(tmp_path / 'pgshape.db').as_posix()}")
    assert db.dialect == "sqlite"
    assert db.is_healthy() is True
    db.close()


def test_sqlalchemy_preserves_existing_records(tmp_path: Path) -> None:
    db_file = tmp_path / "keep.db"
    db = DatabaseManager(db_file)
    inc = db.insert_incident(
        "Overcrowding", "High", "Cam", "Zone", "desc", "act"
    )
    db.insert_metric("Cam", 3, 0.5, 0.1, "Low", 5.0)
    db.close()
    db2 = DatabaseManager(db_file)  # reopen: data must survive
    assert db2.get_incident(inc) is not None
    assert len(db2.get_metrics()) == 1
    # new evidence/analytics surfaces
    summary = db2.get_analytics_summary()
    assert summary["incidents_total"] == 1
    assert summary["peak_people_count"] == 3
    db2.insert_detection_event("Cam", "Zone", "Overcrowding", severity="High", incident_id=inc)
    assert len(db2.get_detection_events()) == 1
    db2.close()


# ---------------------------------------------------------------- AUTH
def test_argon2_and_legacy_bcrypt_verify() -> None:
    h = hash_password("correct horse battery")
    assert h.startswith("$argon2id$")
    assert verify_password("correct horse battery", h) is True
    assert verify_password("wrong", h) is False
    legacy = bcrypt.hashpw(b"legacy-pass", bcrypt.gensalt()).decode()
    assert verify_password("legacy-pass", legacy) is True


def test_login_lockout(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "lock.db")
    assert db.create_user("victim", hash_password("right-password"), "Admin")
    for _ in range(5):
        record_failed_login(db, "victim")
    assert lockout_remaining_seconds(db, "victim") > 0
    # Even the correct password is refused while locked.
    assert authenticate_user(db, "victim", "right-password") is None
    db.close()


def test_refresh_rotation_reuse_and_logout(tmp_path: Path, monkeypatch) -> None:
    client, _db = _make_client(tmp_path, monkeypatch)
    with client:
        boot = client.post(
            "/api/auth/bootstrap-admin",
            json={"username": "admin1", "password": "strongpassword"},
        )
        assert boot.status_code == 200
        refresh1 = boot.json()["refresh_token"]
        refreshed = client.post("/api/auth/refresh", json={"refresh_token": refresh1})
        assert refreshed.status_code == 200, refreshed.text
        refresh2 = refreshed.json()["refresh_token"]
        assert refresh2 != refresh1
        # Reusing the rotated token is detected and revokes the session family.
        reuse = client.post("/api/auth/refresh", json={"refresh_token": refresh1})
        assert reuse.status_code == 401
        assert client.post("/api/auth/refresh", json={"refresh_token": refresh2}).status_code == 401

        # Fresh login, then logout revokes the access token.
        login = client.post(
            "/api/auth/login", json={"username": "admin1", "password": "strongpassword"}
        )
        assert login.status_code == 200
        hdr = {"Authorization": f"Bearer {login.json()['access_token']}"}
        assert client.get("/api/auth/me", headers=hdr).status_code == 200
        out = client.post(
            "/api/auth/logout", headers=hdr,
            json={"refresh_token": login.json()["refresh_token"]},
        )
        assert out.status_code == 200
        assert client.get("/api/auth/me", headers=hdr).status_code == 401


def test_change_password_and_settings_validation(tmp_path: Path, monkeypatch) -> None:
    client, _db = _make_client(tmp_path, monkeypatch)
    with client:
        hdr = _admin_headers(client)
        bad = client.post(
            "/api/auth/change-password", headers=hdr,
            json={"current_password": "nope-nope", "new_password": "brand-new-pass"},
        )
        assert bad.status_code == 401
        assert client.put("/api/settings", headers=hdr, json={"not_a_setting": 1}).status_code == 400
        assert client.put(
            "/api/settings", headers=hdr,
            json={"density_low_max": 5.0, "density_moderate_max": 2.0},
        ).status_code == 400
        ok = client.post(
            "/api/auth/change-password", headers=hdr,
            json={"current_password": "strongpassword", "new_password": "brand-new-pass"},
        )
        assert ok.status_code == 200
        # Old password rejected, new password accepted.
        assert client.post("/api/auth/login", json={"username": "admin1", "password": "strongpassword"}).status_code == 401
        assert client.post("/api/auth/login", json={"username": "admin1", "password": "brand-new-pass"}).status_code == 200


# ---------------------------------------------------------------- POLYGON ZONES
def test_polygon_zone_membership_and_counting() -> None:
    zone = Zone.from_dict(
        {
            "name": "Tri", "x1": 0.0, "y1": 0.0, "x2": 1.0, "y2": 1.0,
            "polygon": [[0.0, 0.0], [0.5, 0.0], [0.0, 0.5]],
            "zone_type": "walkway",
        }
    )
    assert is_point_in_zone(0.1, 0.1, zone) is True
    assert is_point_in_zone(0.4, 0.4, zone) is False
    zm = ZoneManager([zone.to_dict()])
    stats = zm.analyze_zones(
        [{"bbox": (40.0, 40.0, 60.0, 100.0), "track_id": 1}], 640, 480
    )
    # bottom-center (50/640, 100/480) = (0.078, 0.208): inside triangle x+y<=0.5
    assert stats["Tri"]["count"] == 1
    assert stats["Tri"]["zone_type"] == "walkway"
    # rectangle fallback still works for legacy zones without polygon
    legacy = Zone.from_dict({"name": "R", "x1": 0.0, "y1": 0.0, "x2": 0.5, "y2": 0.5})
    assert is_point_in_zone(0.25, 0.25, legacy) is True


# ---------------------------------------------------------------- CAMERAS API
def test_camera_registry_and_connection(tmp_path: Path, monkeypatch) -> None:
    client, _db = _make_client(tmp_path, monkeypatch)
    with client:
        hdr = _admin_headers(client)
        created = client.post(
            "/api/cameras", headers=hdr,
            json={
                "name": "Demo Cam", "source_type": "Sample Video",
                "source_ref": "demo_festival_clip.mp4", "enabled": True,
            },
        )
        assert created.status_code == 201, created.text
        cam = created.json()
        assert cam["status"] == "Offline"  # never Online without verified frame
        assert "source_ref" not in cam  # credentials/references masked
        tested = client.post(f"/api/cameras/{cam['id']}/test-connection", headers=hdr)
        assert tested.status_code == 200, tested.text
        assert tested.json()["online"] is True
        started = client.post(f"/api/cameras/{cam['id']}/start-monitoring", headers=hdr)
        assert started.status_code == 200 and started.json()["started"] is True
        stopped = client.post(f"/api/cameras/{cam['id']}/stop-monitoring", headers=hdr)
        assert stopped.status_code == 200
        assert client.get("/api/datasets", headers=hdr).status_code == 200
        models = client.get("/api/models", headers=hdr)
        assert models.status_code == 200
        assert any(m["name"] == "yolov8n.pt" for m in models.json())


def test_incident_status_lifecycle(tmp_path: Path, monkeypatch) -> None:
    client, db = _make_client(tmp_path, monkeypatch)
    with client:
        hdr = _admin_headers(client)
        inc = db.insert_incident("Overcrowding", "High", "Cam", "Zone", "d", "a")
        prog = client.post(f"/api/incidents/{inc}/status", headers=hdr, json={"status": "In Progress"})
        assert prog.status_code == 200 and prog.json()["status"] == "In Progress"
        dis = client.post(f"/api/incidents/{inc}/dismiss", headers=hdr, json={"reason": "false positive"})
        assert dis.status_code == 200 and dis.json()["status"] == "Dismissed"
        assert dis.json()["dismiss_reason"] == "false positive"


# ---------------------------------------------------------------- MOTION EVENTS
def test_counterflow_detection() -> None:
    zm = ZoneManager(
        [
            {
                "name": "Entry Gate", "x1": 0.0, "y1": 0.0, "x2": 1.0, "y2": 1.0,
                "area_sqm": 25.0, "zone_type": "entry_gate",
                "expected_direction_deg": 0.0, "enabled": True,
            }
        ]
    )
    md = MotionDetector(baseline_window=10, analysis_width=160)
    rng = np.random.default_rng(42)
    texture = rng.integers(40, 240, size=(120, 160, 3), dtype=np.uint8)
    seen_alert = False
    t = 0.0
    for step in range(14):
        t += 0.6
        frame = np.roll(texture, shift=-step * 6, axis=1)  # moving LEFT (opposite expected East)
        res = md.analyze(
            frame, zone_manager=zm, sensitivity=2.0, persistence_sec=99.0,
            current_time=t, counterflow_persistence_sec=1.0,
            counterflow_min_intensity=0.5, counterflow_tolerance_deg=60.0,
        )
        if any(r.get("alert_triggered") for r in res.get("counterflow_results", [])):
            seen_alert = True
    assert seen_alert is True


def test_gate_bottleneck_detection() -> None:
    zm = ZoneManager(
        [
            {
                "name": "Entry Gate", "x1": 0.0, "y1": 0.0, "x2": 1.0, "y2": 1.0,
                "area_sqm": 25.0, "zone_type": "entry_gate", "enabled": True,
            }
        ]
    )
    md = MotionDetector(baseline_window=10, analysis_width=160)
    frame = np.zeros((120, 160, 3), dtype=np.uint8)
    counts = [(1.0, 5), (2.0, 8), (3.0, 10), (4.0, 12), (5.0, 13), (6.0, 14)]
    seen_alert = False
    for now, count in counts:
        res = md.analyze(
            frame, zone_manager=zm, current_time=now,
            zone_stats={"Entry Gate": {"count": count}},
            bottleneck_duration_sec=2.0, bottleneck_min_people=8,
        )
        if any(r.get("alert_triggered") for r in res.get("bottleneck_results", [])):
            seen_alert = True
    assert seen_alert is True


def test_alert_engine_emits_counterflow_incident(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "cf_alert.db")
    engine = AlertEngine(db=db, cooldown_sec=10.0)
    frame = np.zeros((60, 80, 3), dtype=np.uint8)
    motion = {
        "intensity": 1.5, "baseline": 0.5, "alert_triggered": False,
        "counterflow_results": [
            {
                "zone": "Entry Gate", "dominant_angle_deg": 178.0,
                "expected_direction_deg": 0.0, "angle_diff_deg": 178.0,
                "intensity": 1.5, "direction_consistency": 0.8,
                "duration_sec": 3.5, "alert_triggered": True,
            }
        ],
    }
    alerts = engine.process_frame_events(
        camera_name="Cam", annotated_frame=frame, zone_stats={},
        pathway_results={}, fall_results=[], motion_result=motion,
        current_time=100.0,
    )
    assert len(alerts) == 1
    assert alerts[0]["incident_type"] == "Counter-Flow Movement"
    assert len(db.get_detection_events()) == 1
    db.close()


# ---------------------------------------------------------------- CSRNET
def test_csrnet_loads_and_estimates() -> None:
    detector = CSRNetDetector()
    frame = np.full((240, 320, 3), 128, dtype=np.uint8)
    result = detector.estimate(frame)
    assert result["available"] is True, result
    assert result["estimated_count"] is not None
    assert np.isfinite(result["estimated_count"])


@pytest.mark.parametrize("path", [Path("x.db"), "sqlite:///y.db"])
def test_resolve_accepts_paths_and_urls(path) -> None:
    url = resolve_database_url(path)  # type: ignore[arg-type]
    assert url.startswith("sqlite:///")


def test_video_upload_starts_monitoring(tmp_path: Path, monkeypatch) -> None:
    """Chunked streamed upload path (HF blank-start regression)."""
    clip = Path("sample_videos/demo_festival_clip.mp4")
    if not clip.exists():
        pytest.skip("demo clip not present")
    client, _db = _make_client(tmp_path, monkeypatch)
    with client:
        hdr = _admin_headers(client)
        with open(clip, "rb") as fh:
            res = client.post(
                "/api/monitoring/upload",
                headers=hdr,
                files={"file": ("demo_festival_clip.mp4", fh, "video/mp4")},
            )
        assert res.status_code == 200, res.text
        assert res.json()["started"] is True
        assert client.post("/api/monitoring/stop", headers=hdr).status_code == 200
