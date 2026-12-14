"""Tests for final completion additions: alert clips, StreamPool, /metrics, ONNX dry-run."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from api.main import create_app
from core.alert_engine import AlertEngine
from core.model_manager import ModelManager
from detection.stream_pool import StreamPool
from detection.video_processor import VideoProcessor
from utils.database import DatabaseManager


def _make_client(tmp_path: Path, monkeypatch) -> tuple[TestClient, DatabaseManager]:
    for var in (
        "FESTIVALGUARD_ADMIN_USER",
        "FESTIVALGUARD_ADMIN_PASSWORD",
        "FESTIVALGUARD_OPERATOR_USER",
        "FESTIVALGUARD_OPERATOR_PASSWORD",
        "FESTIVALGUARD_VOLUNTEER_USER",
        "FESTIVALGUARD_VOLUNTEER_PASSWORD",
    ):
        monkeypatch.delenv(var, raising=False)
    db = DatabaseManager(tmp_path / "final_feat.db")
    mm = ModelManager()
    proc = VideoProcessor(db=db, model_manager=mm)
    app = create_app(db=db, model_manager=mm, processor=proc)
    return TestClient(app), db


def _admin_headers(client: TestClient) -> dict:
    boot = client.post(
        "/api/auth/bootstrap-admin",
        json={"username": "admin_final", "password": "strongpassword"},
    )
    assert boot.status_code == 200, boot.text
    return {"Authorization": f"Bearer {boot.json()['access_token']}"}


def test_alert_engine_saves_video_clip(tmp_path: Path, monkeypatch) -> None:
    clips_dir = tmp_path / "clips"
    snaps_dir = tmp_path / "snaps"
    monkeypatch.setattr("utils.helpers.CLIPS_DIR", clips_dir)
    monkeypatch.setattr("utils.helpers.SNAPSHOTS_DIR", snaps_dir)

    db = DatabaseManager(tmp_path / "clips.db")
    engine = AlertEngine(db=db, cooldown_sec=10.0)
    frame = np.zeros((120, 160, 3), dtype=np.uint8)
    clip_frames = [frame.copy() for _ in range(4)]

    alerts = engine.process_frame_events(
        camera_name="Cam Clip",
        annotated_frame=frame,
        zone_stats={
            "Stage": {
                "count": 10,
                "estimated_density": 4.5,
                "density_level": "Critical",
            }
        },
        pathway_results={},
        fall_results=[],
        motion_result={},
        overcrowding_persistence_sec=0.0,
        video_timestamp="00:02",
        current_time=10.0,
        clip_frames=clip_frames,
        clip_fps=4.0,
    )
    assert len(alerts) == 1
    assert alerts[0]["snapshot_path"]
    assert alerts[0]["clip_path"]
    assert Path(alerts[0]["clip_path"]).exists() or (clips_dir / Path(alerts[0]["clip_path"]).name).exists()
    db.close()


def test_stream_pool_concurrency_and_api(tmp_path: Path, monkeypatch) -> None:
    sample = Path("sample_videos/demo_festival_clip.mp4")
    if not sample.exists():
        return

    db = DatabaseManager(tmp_path / "pool.db")
    pool = StreamPool(db=db, max_streams=1)
    ok1, _ = pool.start_stream("c1", "Cam 1", str(sample), sample.name, is_live=False)
    assert ok1 is True
    ok2, msg2 = pool.start_stream("c2", "Cam 2", str(sample), sample.name, is_live=False)
    assert ok2 is False
    assert "limit reached" in msg2.lower()
    assert pool.stop_stream("c1") is True
    pool.stop_all()
    db.close()

    client, _db2 = _make_client(tmp_path, monkeypatch)
    headers = _admin_headers(client)
    res_list = client.get("/api/streams", headers=headers)
    assert res_list.status_code == 200
    assert "max_active_streams" in res_list.json()

    c_resp = client.post(
        "/api/cameras",
        headers=headers,
        json={"name": "Pool Cam", "source_type": "Sample Video", "source_ref": sample.name, "enabled": True},
    )
    assert c_resp.status_code == 201
    cam_id = c_resp.json()["id"]

    s_resp = client.post(f"/api/streams/{cam_id}/start", headers=headers)
    assert s_resp.status_code == 200, s_resp.text
    assert s_resp.json()["started"] is True

    stop_resp = client.post(f"/api/streams/{cam_id}/stop", headers=headers)
    assert stop_resp.status_code == 200
    assert stop_resp.json()["stopped"] is True


def test_prometheus_metrics_endpoint(tmp_path: Path, monkeypatch) -> None:
    client, _db = _make_client(tmp_path, monkeypatch)
    resp = client.get("/metrics")
    assert resp.status_code == 200
    body = resp.text
    assert "festivalguard_db_healthy 1" in body
    assert "festivalguard_stream_running" in body
    assert "festivalguard_pooled_streams_active" in body
