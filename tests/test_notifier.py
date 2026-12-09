"""Tests for multi-channel NotificationDispatcher, DB logs, and AlertEngine wiring."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import MagicMock, patch

import numpy as np

from core.alert_engine import AlertEngine
from core.notifier import NotificationDispatcher
from utils.database import DatabaseManager


def _sample_incident(snapshot_path: str | None = None) -> Dict[str, Any]:
    return {
        "id": "INC-20261208-TEST",
        "incident_type": "Critical Crowd Density",
        "severity": "Critical",
        "camera_name": "Gate Cam 01",
        "zone_name": "Stage Front",
        "created_at": "2026-12-08 15:00:00",
        "video_timestamp": "01:12",
        "description": "Critical density in Stage Front: 45 people.",
        "recommended_action": "Pause entry and open relief corridors.",
        "status": "Open",
        "snapshot_path": snapshot_path,
    }


def test_severity_threshold_filtering(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "notif_sev.db")
    dispatcher = NotificationDispatcher(
        db=db,
        settings={
            "notifications_enabled": True,
            "notification_min_severity": "High",
            "notify_webhook_enabled": True,
            "notify_webhook_url": "https://example.com/hook",
        },
    )
    low_inc = _sample_incident()
    low_inc["severity"] = "Moderate"
    assert dispatcher.should_notify(low_inc) is False
    assert dispatcher.dispatch_sync(low_inc) == []

    high_inc = _sample_incident()
    high_inc["severity"] = "High"
    assert dispatcher.should_notify(high_inc) is True
    db.close()


def test_webhook_and_twilio_dispatch_and_db_logging(
    tmp_path: Path, monkeypatch: Any
) -> None:
    db = DatabaseManager(tmp_path / "notif_channels.db")
    monkeypatch.setenv("FESTIVALGUARD_TWILIO_ACCOUNT_SID", "AC123456")
    monkeypatch.setenv("FESTIVALGUARD_TWILIO_AUTH_TOKEN", "secret_token")
    monkeypatch.setenv("FESTIVALGUARD_TWILIO_SMS_FROM", "+15550001111")
    monkeypatch.setenv("FESTIVALGUARD_TWILIO_WHATSAPP_FROM", "+14155238886")

    dispatcher = NotificationDispatcher(
        db=db,
        settings={
            "notifications_enabled": True,
            "notification_min_severity": "High",
            "notify_webhook_enabled": True,
            "notify_webhook_url": "https://hooks.example.org/services/test",
            "notify_twilio_sms_enabled": True,
            "notify_twilio_sms_to": "+15551112222",
            "notify_twilio_whatsapp_enabled": True,
            "notify_twilio_whatsapp_to": "+15553334444",
        },
    )

    captured_requests: List[Any] = []

    class _FakeResp:
        status = 200

        def __init__(self, body: bytes = b'{"sid": "SM999"}') -> None:
            self._body = body

        def read(self) -> bytes:
            return self._body

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

    def _fake_urlopen(req: Any, timeout: float = 8.0) -> _FakeResp:
        captured_requests.append((req.full_url, req.data, dict(req.headers), timeout))
        return _FakeResp()

    with patch("core.notifier.urllib.request.urlopen", side_effect=_fake_urlopen):
        results = dispatcher.dispatch_sync(_sample_incident())

    assert len(results) == 3
    assert all(r["status"] == "Sent" for r in results)

    # Verify webhook JSON payload
    wh_url, wh_data, _, _ = captured_requests[0]
    assert wh_url == "https://hooks.example.org/services/test"
    wh_json = json.loads(wh_data.decode("utf-8"))
    assert wh_json["incident"]["id"] == "INC-20261208-TEST"
    assert "Critical Crowd Density" in wh_json["text"]

    # Verify Twilio SMS & WhatsApp formatting
    sms_url, sms_data, sms_headers, _ = captured_requests[1]
    assert "AC123456/Messages.json" in sms_url
    assert sms_headers["Authorization"].startswith("Basic ")
    assert b"To=%2B15551112222" in sms_data

    _, wa_data, _, _ = captured_requests[2]
    assert b"From=whatsapp%3A%2B14155238886" in wa_data
    assert b"To=whatsapp%3A%2B15553334444" in wa_data

    # Verify SQLite delivery logs
    logs = db.get_notification_logs(incident_id="INC-20261208-TEST")
    assert len(logs) == 3
    assert {l["channel"] for l in logs} == {"Webhook", "Twilio SMS", "Twilio WhatsApp"}
    db.close()


def test_smtp_email_dispatch_with_snapshot(tmp_path: Path, monkeypatch: Any) -> None:
    db = DatabaseManager(tmp_path / "notif_email.db")
    monkeypatch.setenv("FESTIVALGUARD_SMTP_PASSWORD", "smtp_app_pw")

    snap_file = tmp_path / "snap.jpg"
    snap_file.write_bytes(b"\xff\xd8\xff\xe0FAKEJPEG")

    dispatcher = NotificationDispatcher(
        db=db,
        settings={
            "notifications_enabled": True,
            "notification_min_severity": "Moderate",
            "notify_email_enabled": True,
            "notify_email_recipients": "ops@festival.org, lead@festival.org",
            "smtp_host": "smtp.example.org",
            "smtp_port": 587,
            "smtp_user": "alerts@festival.org",
            "smtp_use_tls": True,
        },
    )

    fake_smtp = MagicMock()
    fake_smtp.__enter__.return_value = fake_smtp

    with patch("core.notifier.smtplib.SMTP", return_value=fake_smtp):
        results = dispatcher.dispatch_sync(_sample_incident(snapshot_path=str(snap_file)))

    assert len(results) == 1
    assert results[0]["status"] == "Sent"
    fake_smtp.starttls.assert_called_once()
    fake_smtp.login.assert_called_once_with("alerts@festival.org", "smtp_app_pw")
    fake_smtp.send_message.assert_called_once()
    sent_msg = fake_smtp.send_message.call_args[0][0]
    assert "Critical Alert" in sent_msg["Subject"]
    assert len(list(sent_msg.iter_attachments())) == 1
    db.close()


def test_alert_engine_triggers_async_notification(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "notif_async.db")
    dispatcher = NotificationDispatcher(
        db=db,
        settings={
            "notifications_enabled": True,
            "notification_min_severity": "High",
            "notify_webhook_enabled": True,
            "notify_webhook_url": "https://hooks.example.org/alert",
        },
    )
    engine = AlertEngine(db=db, cooldown_sec=10.0, notifier=dispatcher)
    frame = np.zeros((100, 120, 3), dtype=np.uint8)
    zone_stats = {
        "Entry Gate": {
            "zone": "Entry Gate",
            "count": 30,
            "area_sqm": 10.0,
            "estimated_density": 3.0,
            "density_level": "High",
            "is_pathway": False,
        }
    }
    empty_motion = {"intensity": 0.1, "baseline": 0.1, "alert_triggered": False}

    class _OkResp:
        status = 204

        def __enter__(self) -> "_OkResp":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

    with patch("core.notifier.urllib.request.urlopen", return_value=_OkResp()) as mock_open:
        engine.process_frame_events(
            camera_name="Cam1",
            annotated_frame=frame,
            zone_stats=zone_stats,
            pathway_results={},
            fall_results=[],
            motion_result=empty_motion,
            overcrowding_persistence_sec=2.0,
            video_timestamp="00:00",
            current_time=0.0,
        )
        alerts = engine.process_frame_events(
            camera_name="Cam1",
            annotated_frame=frame,
            zone_stats=zone_stats,
            pathway_results={},
            fall_results=[],
            motion_result=empty_motion,
            overcrowding_persistence_sec=2.0,
            video_timestamp="00:03",
            current_time=2.5,
        )
        assert len(alerts) == 1
        assert dispatcher.flush(timeout=5.0) is True
        mock_open.assert_called_once()

    logs = db.get_notification_logs(incident_id=alerts[0]["id"])
    assert len(logs) == 1
    assert logs[0]["status"] == "Sent"
    dispatcher.stop()
    db.close()
