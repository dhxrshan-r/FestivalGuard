"""Asynchronous multi-channel safety alert notification dispatcher."""

from __future__ import annotations

import base64
import json
import logging
import os
import queue
import smtplib
import threading
import urllib.error
import urllib.parse
import urllib.request
from email.message import EmailMessage
from typing import Any, Dict, List, Optional

from config import APP_NAME, DEFAULT_SETTINGS
from core.risk_engine import SEVERITY_RANK
from utils.database import DatabaseManager
from utils.helpers import now_iso, resolve_project_path

logger = logging.getLogger(__name__)


def _parse_csv_list(raw: Any) -> List[str]:
    """Split comma- or semicolon-separated recipients into clean non-empty items."""
    if not raw:
        return []
    text = str(raw).replace(";", ",")
    return [item.strip() for item in text.split(",") if item.strip()]


def _env_bool(name: str, default: bool = True) -> bool:
    val = os.getenv(name)
    if val is None or not val.strip():
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def _mask_url(url: str) -> str:
    """Return scheme + host without leaking full webhook secret tokens."""
    if not url:
        return ""
    try:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme and parsed.netloc:
            return f"{parsed.scheme}://{parsed.netloc}/***"
    except Exception:
        pass
    return "***"


class NotificationDispatcher:
    """Dispatches incident alerts across Email (SMTP), Webhook, and Twilio SMS/WhatsApp.

    Uses a bounded background queue so video frame processing never blocks on network I/O.
    Secrets (SMTP password, Twilio auth token, SID) are read from environment variables.
    """

    def __init__(
        self,
        db: DatabaseManager,
        settings: Optional[Dict[str, Any]] = None,
        timeout_sec: float = 8.0,
        max_queue_size: int = 100,
    ) -> None:
        self.db = db
        self._lock = threading.RLock()
        self.settings: Dict[str, Any] = dict(DEFAULT_SETTINGS)
        if settings:
            self.settings.update(settings)
        self.timeout_sec = float(timeout_sec)

        self._queue: queue.Queue[Optional[Dict[str, Any]]] = queue.Queue(
            maxsize=max_queue_size
        )
        self._worker: Optional[threading.Thread] = None

    def update_settings(self, settings: Dict[str, Any]) -> None:
        """Thread-safely update runtime notification settings."""
        with self._lock:
            self.settings.update(settings)

    def _ensure_worker(self) -> None:
        with self._lock:
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(
                    target=self._worker_loop,
                    name="FestivalGuardNotifier",
                    daemon=True,
                )
                self._worker.start()

    def _worker_loop(self) -> None:
        while True:
            item = self._queue.get()
            try:
                if item is None:
                    return
                self.dispatch_sync(
                    incident=item["incident"],
                    force=bool(item.get("force", False)),
                    channels=item.get("channels"),
                )
            except Exception as exc:
                logger.exception("Notification worker error: %s", exc)
            finally:
                self._queue.task_done()

    def flush(self, timeout: float = 5.0) -> bool:
        """Wait for queued notifications to finish dispatching (mainly for tests/shutdown)."""
        deadline = threading.Event()
        result = {"done": False}

        def _waiter() -> None:
            self._queue.join()
            result["done"] = True
            deadline.set()

        t = threading.Thread(target=_waiter, daemon=True)
        t.start()
        deadline.wait(timeout=timeout)
        return result["done"]

    def stop(self) -> None:
        """Stop background notification worker cleanly."""
        with self._lock:
            worker = self._worker
            self._worker = None
        if worker is not None and worker.is_alive():
            try:
                self._queue.put_nowait(None)
                worker.join(timeout=2.0)
            except queue.Full:
                pass

    def should_notify(self, incident: Dict[str, Any], force: bool = False) -> bool:
        """Check master notification toggle and severity threshold."""
        if force:
            return True
        with self._lock:
            cfg = dict(self.settings)
        if not cfg.get("notifications_enabled", False):
            return False
        min_sev = str(cfg.get("notification_min_severity", "High"))
        inc_sev = str(incident.get("severity", "Low"))
        return SEVERITY_RANK.get(inc_sev, 0) >= SEVERITY_RANK.get(min_sev, 2)

    def notify_incident(
        self,
        incident: Dict[str, Any],
        force: bool = False,
        channels: Optional[List[str]] = None,
    ) -> bool:
        """Non-blockingly enqueue an incident for multi-channel notification."""
        if not self.should_notify(incident, force=force):
            return False
        self._ensure_worker()
        try:
            self._queue.put_nowait(
                {"incident": dict(incident), "force": force, "channels": channels}
            )
            return True
        except queue.Full:
            logger.warning(
                "Notification queue full; dropping alert notification for %s",
                incident.get("id"),
            )
            return False

    def dispatch_sync(
        self,
        incident: Dict[str, Any],
        force: bool = False,
        channels: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        """Synchronously dispatch enabled channels and persist delivery logs."""
        if not self.should_notify(incident, force=force):
            return []

        with self._lock:
            cfg = dict(self.settings)

        results: List[Dict[str, Any]] = []
        target_set = set(channels) if channels else None

        def _want(ch_name: str, cfg_flag: str) -> bool:
            if target_set is not None:
                return ch_name in target_set
            return bool(cfg.get(cfg_flag, False))

        if _want("Email", "notify_email_enabled"):
            results.extend(self._dispatch_email(incident, cfg))

        if _want("Webhook", "notify_webhook_enabled"):
            results.extend(self._dispatch_webhook(incident, cfg))

        if _want("Twilio SMS", "notify_twilio_sms_enabled"):
            results.extend(
                self._dispatch_twilio(
                    incident=incident,
                    cfg=cfg,
                    channel="Twilio SMS",
                    recipients=_parse_csv_list(cfg.get("notify_twilio_sms_to", "")),
                    from_env="FESTIVALGUARD_TWILIO_SMS_FROM",
                    whatsapp=False,
                )
            )

        if _want("Twilio WhatsApp", "notify_twilio_whatsapp_enabled"):
            results.extend(
                self._dispatch_twilio(
                    incident=incident,
                    cfg=cfg,
                    channel="Twilio WhatsApp",
                    recipients=_parse_csv_list(cfg.get("notify_twilio_whatsapp_to", "")),
                    from_env="FESTIVALGUARD_TWILIO_WHATSAPP_FROM",
                    whatsapp=True,
                )
            )

        return results

    def send_test_notifications(
        self, channels: Optional[List[str]] = None
    ) -> List[Dict[str, Any]]:
        """Send a synthetic test alert across active (or specified) channels."""
        test_incident = {
            "id": f"TEST-{now_iso().replace(':', '').replace(' ', '-')}",
            "incident_type": "System Test Alert",
            "severity": "High",
            "camera_name": str(self.settings.get("camera_name", "Main Festival Cam 01")),
            "zone_name": "Control Room Verification",
            "created_at": now_iso(),
            "video_timestamp": "00:00",
            "description": "Manual multi-channel notification test triggered from Settings.",
            "recommended_action": "No action required — verify alert formatting and delivery.",
            "status": "Open",
            "snapshot_path": None,
        }
        return self.dispatch_sync(test_incident, force=True, channels=channels)

    def get_channel_readiness(
        self, settings: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Dict[str, Any]]:
        """Summarize configuration readiness without exposing secret credentials."""
        cfg = dict(self.settings)
        if settings:
            cfg.update(settings)

        smtp_host = str(cfg.get("smtp_host") or os.getenv("FESTIVALGUARD_SMTP_HOST", "")).strip()
        smtp_user = str(cfg.get("smtp_user") or os.getenv("FESTIVALGUARD_SMTP_USER", "")).strip()
        smtp_pass_ok = bool(os.getenv("FESTIVALGUARD_SMTP_PASSWORD", "").strip())
        email_recips = _parse_csv_list(cfg.get("notify_email_recipients", ""))

        webhook_url = str(
            cfg.get("notify_webhook_url") or os.getenv("FESTIVALGUARD_WEBHOOK_URL", "")
        ).strip()

        tw_sid = bool(os.getenv("FESTIVALGUARD_TWILIO_ACCOUNT_SID", "").strip())
        tw_tok = bool(os.getenv("FESTIVALGUARD_TWILIO_AUTH_TOKEN", "").strip())
        tw_sms_from = bool(os.getenv("FESTIVALGUARD_TWILIO_SMS_FROM", "").strip())
        tw_wa_from = bool(os.getenv("FESTIVALGUARD_TWILIO_WHATSAPP_FROM", "").strip())

        return {
            "Email": {
                "enabled": bool(cfg.get("notify_email_enabled", False)),
                "ready": bool(smtp_host and email_recips and (not smtp_user or smtp_pass_ok)),
                "smtp_host": smtp_host or "Not set",
                "password_env_set": smtp_pass_ok,
                "recipient_count": len(email_recips),
            },
            "Webhook": {
                "enabled": bool(cfg.get("notify_webhook_enabled", False)),
                "ready": bool(webhook_url),
                "target_masked": _mask_url(webhook_url) or "Not set",
            },
            "Twilio SMS": {
                "enabled": bool(cfg.get("notify_twilio_sms_enabled", False)),
                "ready": bool(
                    tw_sid
                    and tw_tok
                    and tw_sms_from
                    and _parse_csv_list(cfg.get("notify_twilio_sms_to", ""))
                ),
                "sid_env_set": tw_sid,
                "token_env_set": tw_tok,
                "from_env_set": tw_sms_from,
                "recipient_count": len(_parse_csv_list(cfg.get("notify_twilio_sms_to", ""))),
            },
            "Twilio WhatsApp": {
                "enabled": bool(cfg.get("notify_twilio_whatsapp_enabled", False)),
                "ready": bool(
                    tw_sid
                    and tw_tok
                    and tw_wa_from
                    and _parse_csv_list(cfg.get("notify_twilio_whatsapp_to", ""))
                ),
                "sid_env_set": tw_sid,
                "token_env_set": tw_tok,
                "from_env_set": tw_wa_from,
                "recipient_count": len(
                    _parse_csv_list(cfg.get("notify_twilio_whatsapp_to", ""))
                ),
            },
        }

    # ------------------------------------------------------------------
    # Channel Implementations
    # ------------------------------------------------------------------
    def _record_result(
        self,
        incident_id: Optional[str],
        channel: str,
        recipient: str,
        status: str,
        detail: str,
    ) -> Dict[str, Any]:
        self.db.insert_notification_log(
            incident_id=incident_id,
            channel=channel,
            recipient=recipient,
            status=status,
            detail=detail,
        )
        return {
            "incident_id": incident_id,
            "channel": channel,
            "recipient": recipient,
            "status": status,
            "detail": detail,
        }

    @staticmethod
    def _format_alert_text(incident: Dict[str, Any]) -> str:
        vid_ts = incident.get("video_timestamp") or "N/A"
        return (
            f"[{incident.get('severity', 'High')}] {incident.get('incident_type', 'Safety Alert')}\n"
            f"Incident ID: {incident.get('id', 'N/A')}\n"
            f"Camera: {incident.get('camera_name', 'Unknown')} | Zone: {incident.get('zone_name', 'Unknown')}\n"
            f"Time: {incident.get('created_at', now_iso())} (Video: {vid_ts})\n"
            f"Details: {incident.get('description', '')}\n"
            f"Recommended Action: {incident.get('recommended_action', '')}"
        )

    def _dispatch_email(
        self, incident: Dict[str, Any], cfg: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        recipients = _parse_csv_list(cfg.get("notify_email_recipients", ""))
        host = str(cfg.get("smtp_host") or os.getenv("FESTIVALGUARD_SMTP_HOST", "")).strip()
        port_raw = cfg.get("smtp_port") or os.getenv("FESTIVALGUARD_SMTP_PORT", "587")
        port = int(port_raw) if str(port_raw).isdigit() else 587
        user = str(cfg.get("smtp_user") or os.getenv("FESTIVALGUARD_SMTP_USER", "")).strip()
        password = os.getenv("FESTIVALGUARD_SMTP_PASSWORD", "")
        sender = (
            str(cfg.get("smtp_from") or os.getenv("FESTIVALGUARD_SMTP_FROM", "")).strip()
            or user
            or "alerts@festivalguard.local"
        )
        use_tls = bool(
            cfg.get("smtp_use_tls", _env_bool("FESTIVALGUARD_SMTP_USE_TLS", True))
        )

        inc_id = incident.get("id")
        if not recipients or not host:
            return [
                self._record_result(
                    inc_id,
                    "Email",
                    ",".join(recipients) or "unconfigured",
                    "Skipped",
                    "Missing SMTP host or email recipients.",
                )
            ]

        msg = EmailMessage()
        msg["Subject"] = (
            f"[{APP_NAME}] {incident.get('severity', 'High')} Alert: "
            f"{incident.get('incident_type')} ({incident.get('zone_name')})"
        )
        msg["From"] = sender
        msg["To"] = ", ".join(recipients)
        msg.set_content(self._format_alert_text(incident))

        snap_path = resolve_project_path(incident.get("snapshot_path"))
        if snap_path and snap_path.exists() and snap_path.is_file():
            try:
                msg.add_attachment(
                    snap_path.read_bytes(),
                    maintype="image",
                    subtype="jpeg",
                    filename=snap_path.name,
                )
            except Exception as exc:
                logger.warning("Could not attach snapshot to email: %s", exc)

        try:
            if port == 465 and not use_tls:
                with smtplib.SMTP_SSL(host, port, timeout=self.timeout_sec) as server:
                    if user and password:
                        server.login(user, password)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(host, port, timeout=self.timeout_sec) as server:
                    if use_tls:
                        server.starttls()
                    if user and password:
                        server.login(user, password)
                    server.send_message(msg)
            return [
                self._record_result(
                    inc_id,
                    "Email",
                    ", ".join(recipients),
                    "Sent",
                    f"Delivered via {host}:{port}",
                )
            ]
        except Exception as exc:
            logger.warning("Email alert dispatch failed: %s", exc)
            return [
                self._record_result(
                    inc_id, "Email", ", ".join(recipients), "Failed", str(exc)
                )
            ]

    def _dispatch_webhook(
        self, incident: Dict[str, Any], cfg: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        url = str(
            cfg.get("notify_webhook_url") or os.getenv("FESTIVALGUARD_WEBHOOK_URL", "")
        ).strip()
        inc_id = incident.get("id")
        if not url:
            return [
                self._record_result(
                    inc_id, "Webhook", "unconfigured", "Skipped", "Missing webhook URL."
                )
            ]
        if not url.lower().startswith(("http://", "https://")):
            return [
                self._record_result(
                    inc_id,
                    "Webhook",
                    _mask_url(url),
                    "Failed",
                    "Webhook URL must start with http:// or https://.",
                )
            ]

        payload = {
            "app": APP_NAME,
            "text": self._format_alert_text(incident),
            "incident": {
                "id": inc_id,
                "incident_type": incident.get("incident_type"),
                "severity": incident.get("severity"),
                "camera_name": incident.get("camera_name"),
                "zone_name": incident.get("zone_name"),
                "created_at": incident.get("created_at"),
                "video_timestamp": incident.get("video_timestamp"),
                "description": incident.get("description"),
                "recommended_action": incident.get("recommended_action"),
                "status": incident.get("status"),
            },
        }
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json", "User-Agent": APP_NAME},
            method="POST",
        )
        masked = _mask_url(url)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                code = getattr(resp, "status", 200)
                return [
                    self._record_result(
                        inc_id, "Webhook", masked, "Sent", f"HTTP {code}"
                    )
                ]
        except Exception as exc:
            logger.warning("Webhook alert dispatch failed: %s", exc)
            return [self._record_result(inc_id, "Webhook", masked, "Failed", str(exc))]

    def _dispatch_twilio(
        self,
        incident: Dict[str, Any],
        cfg: Dict[str, Any],
        channel: str,
        recipients: List[str],
        from_env: str,
        whatsapp: bool,
    ) -> List[Dict[str, Any]]:
        del cfg  # Twilio credentials are read exclusively from environment variables
        inc_id = incident.get("id")
        account_sid = os.getenv("FESTIVALGUARD_TWILIO_ACCOUNT_SID", "").strip()
        auth_token = os.getenv("FESTIVALGUARD_TWILIO_AUTH_TOKEN", "").strip()
        from_num = os.getenv(from_env, "").strip()

        if not account_sid or not auth_token or not from_num or not recipients:
            return [
                self._record_result(
                    inc_id,
                    channel,
                    ", ".join(recipients) or "unconfigured",
                    "Skipped",
                    f"Missing Twilio env credentials ({from_env}) or recipients.",
                )
            ]

        if whatsapp and not from_num.startswith("whatsapp:"):
            from_num = f"whatsapp:{from_num}"

        endpoint = (
            f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Messages.json"
        )
        auth_b64 = base64.b64encode(f"{account_sid}:{auth_token}".encode("utf-8")).decode(
            "ascii"
        )
        body_text = self._format_alert_text(incident)
        results: List[Dict[str, Any]] = []

        for raw_to in recipients:
            to_num = (
                raw_to
                if (not whatsapp or raw_to.startswith("whatsapp:"))
                else f"whatsapp:{raw_to}"
            )
            form = urllib.parse.urlencode(
                {"From": from_num, "To": to_num, "Body": body_text}
            ).encode("utf-8")
            req = urllib.request.Request(
                endpoint,
                data=form,
                headers={
                    "Authorization": f"Basic {auth_b64}",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                    resp_body = json.loads(resp.read().decode("utf-8") or "{}")
                    sid = resp_body.get("sid", "ok")
                    results.append(
                        self._record_result(
                            inc_id, channel, to_num, "Sent", f"Twilio SID: {sid}"
                        )
                    )
            except urllib.error.HTTPError as exc:
                err_msg = f"HTTP {exc.code}: {exc.reason}"
                logger.warning("%s failed for %s: %s", channel, to_num, err_msg)
                results.append(
                    self._record_result(inc_id, channel, to_num, "Failed", err_msg)
                )
            except Exception as exc:
                logger.warning("%s failed for %s: %s", channel, to_num, exc)
                results.append(
                    self._record_result(inc_id, channel, to_num, "Failed", str(exc))
                )
        return results
