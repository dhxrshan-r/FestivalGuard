"""Integration tests for FastAPI JWT auth, RBAC, audit logs, zones, incidents, and WebSockets."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from api.main import create_app
from core.model_manager import ModelManager
from detection.video_processor import VideoProcessor
from utils.database import DatabaseManager


def _make_client(tmp_path: Path, monkeypatch: object) -> tuple[TestClient, DatabaseManager]:
    for var in (
        "FESTIVALGUARD_ADMIN_USER",
        "FESTIVALGUARD_ADMIN_PASSWORD",
        "FESTIVALGUARD_OPERATOR_USER",
        "FESTIVALGUARD_OPERATOR_PASSWORD",
        "FESTIVALGUARD_VOLUNTEER_USER",
        "FESTIVALGUARD_VOLUNTEER_PASSWORD",
    ):
        monkeypatch.delenv(var, raising=False)  # type: ignore[attr-defined]
    db = DatabaseManager(tmp_path / "api_test.db")
    mm = ModelManager()
    proc = VideoProcessor(db=db, model_manager=mm)
    app = create_app(db=db, model_manager=mm, processor=proc)
    return TestClient(app), db


def test_jwt_auth_rbac_and_audit_logs(tmp_path: Path, monkeypatch: object) -> None:
    client, db = _make_client(tmp_path, monkeypatch)
    with client:
        # Initially empty users
        st_res = client.get("/api/auth/status")
        assert st_res.status_code == 200
        assert st_res.json()["has_users"] is False

        # Protected endpoints require JWT
        assert client.get("/api/health").status_code == 401

        # Bootstrap Admin
        boot = client.post(
            "/api/auth/bootstrap-admin",
            json={"username": "admin1", "password": "strongpassword"},
        )
        assert boot.status_code == 200
        admin_token = boot.json()["access_token"]
        admin_hdr = {"Authorization": f"Bearer {admin_token}"}

        # Create a Field Volunteer user
        cu = client.post(
            "/api/users",
            headers=admin_hdr,
            json={
                "username": "vol1",
                "password": "volunteerpass",
                "role": "Field Volunteer",
            },
        )
        assert cu.status_code == 201

        # Volunteer login
        vol_login = client.post(
            "/api/auth/login",
            json={"username": "vol1", "password": "volunteerpass"},
        )
        assert vol_login.status_code == 200
        vol_hdr = {"Authorization": f"Bearer {vol_login.json()['access_token']}"}

        # Volunteer cannot update settings or export PDF
        assert (
            client.put("/api/settings", headers=vol_hdr, json={"alert_cooldown_sec": 15}).status_code
            == 403
        )
        assert client.get("/api/reports/pdf", headers=vol_hdr).status_code == 403

        # Admin can update settings, zones, and read audit logs
        upd = client.put(
            "/api/settings", headers=admin_hdr, json={"alert_cooldown_sec": 15.0}
        )
        assert upd.status_code == 200
        assert upd.json()["settings"]["alert_cooldown_sec"] == 15.0

        aud = client.get("/api/audit-logs", headers=admin_hdr)
        assert aud.status_code == 200
        actions = {row["action"] for row in aud.json()}
        assert {"BOOTSTRAP_ADMIN", "CREATE_USER", "LOGIN", "UPDATE_SETTINGS"}.issubset(actions)

        # Health & PDF endpoints succeed for Admin
        health = client.get("/api/health", headers=admin_hdr)
        assert health.status_code == 200
        assert health.json()["database_healthy"] is True

        pdf = client.get("/api/reports/pdf", headers=admin_hdr)
        assert pdf.status_code == 200
        assert pdf.content[:4] == b"%PDF"
    db.close()


def test_api_incidents_zones_and_websocket(tmp_path: Path, monkeypatch: object) -> None:
    client, db = _make_client(tmp_path, monkeypatch)
    with client:
        boot = client.post(
            "/api/auth/bootstrap-admin",
            json={"username": "ops_admin", "password": "password123"},
        )
        token = boot.json()["access_token"]
        hdr = {"Authorization": f"Bearer {token}"}

        # Insert an incident and walk through ack -> assign -> resolve
        inc_id = db.insert_incident(
            incident_type="Overcrowding",
            severity="High",
            camera_name="Gate Cam",
            zone_name="Entry Gate",
            description="High density test",
            recommended_action="Open relief gate",
        )

        ack = client.post(f"/api/incidents/{inc_id}/acknowledge", headers=hdr)
        assert ack.status_code == 200
        assert ack.json()["status"] == "Acknowledged"

        asg = client.post(
            f"/api/incidents/{inc_id}/assign",
            headers=hdr,
            json={"assigned_to": "marshal_a"},
        )
        assert asg.status_code == 200
        assert asg.json()["status"] == "Assigned"
        assert asg.json()["assigned_to"] == "marshal_a"

        res = client.post(
            f"/api/incidents/{inc_id}/resolve",
            headers=hdr,
            json={"resolution_notes": "Cleared gate"},
        )
        assert res.status_code == 200
        assert res.json()["status"] == "Resolved"

        # Zones update
        zones_res = client.get("/api/zones", headers=hdr)
        assert zones_res.status_code == 200
        zones = zones_res.json()
        zones[0]["area_sqm"] = 42.0
        put_z = client.put("/api/zones", headers=hdr, json=zones)
        assert put_z.status_code == 200
        assert put_z.json()[0]["area_sqm"] == 42.0

        # WebSocket telemetry push
        with client.websocket_connect(f"/api/ws/telemetry?token={token}") as ws:
            msg = ws.receive_json()
            assert "status" in msg
            assert "telemetry" in msg
            assert "playback" in msg

        # Playback options & error handling when no source is loaded
        pb = client.post(
            "/api/monitoring/playback",
            headers=hdr,
            json={"loop": True, "speed": 1.5},
        )
        assert pb.status_code == 200
        assert pb.json()["loop_playback"] is True
        assert pb.json()["playback_speed"] == 1.5
        assert client.post("/api/monitoring/replay", headers=hdr).status_code == 400
        assert client.post("/api/monitoring/seek", headers=hdr, json={"seconds": 2.0}).status_code == 400
    db.close()


def test_source_video_transcodes_mp4v_for_browser(tmp_path: Path, monkeypatch: object) -> None:
    import cv2
    import numpy as np

    from api.main import _get_browser_playable_video, _read_video_fourcc

    clip_path = tmp_path / "legacy_mp4v.mp4"
    writer = cv2.VideoWriter(
        str(clip_path),
        cv2.VideoWriter_fourcc(*"mp4v"),
        10.0,
        (160, 120),
    )
    assert writer.isOpened()
    frame = np.zeros((120, 160, 3), dtype=np.uint8)
    for _ in range(5):
        writer.write(frame)
    writer.release()

    playable_path, media_type = _get_browser_playable_video(clip_path)
    assert playable_path.exists()
    assert playable_path.stat().st_size > 0
    assert media_type in {"video/mp4", "video/webm"}
    fourcc = _read_video_fourcc(playable_path)
    assert fourcc in {"h264", "avc1", "x264", "av01", "vp80", "vp90"}

    # Second call should reuse the cached file
    playable_path_2, media_type_2 = _get_browser_playable_video(clip_path)
    assert playable_path_2 == playable_path
    assert media_type_2 == media_type

    client, db = _make_client(tmp_path, monkeypatch)
    with client:
        boot = client.post(
            "/api/auth/bootstrap-admin",
            json={"username": "vid_admin", "password": "password123"},
        )
        token = boot.json()["access_token"]
        proc = client.app.state.processor
        with proc._lock:
            proc._source_value = str(clip_path)
            proc.is_live_source = False

        res = client.get(
            f"/api/monitoring/source-video?token={token}",
            headers={"Range": "bytes=0-255"},
        )
        assert res.status_code in (200, 206)
        assert res.headers["content-type"] in {"video/mp4", "video/webm"}
        assert len(res.content) > 0
    db.close()
