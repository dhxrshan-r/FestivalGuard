"""SQLAlchemy-backed persistence layer for FestivalGuard AI (Option B).

Public API is backward compatible with the previous raw-sqlite3 implementation
(used by the frozen Streamlit app and the test-suite): same method names,
signatures and dict return shapes. Storage is selected by ``DATABASE_URL``
(see ``db/session.py``); SQLite is the local-development default and
PostgreSQL models/migrations are portable. Existing SQLite records are
preserved — schema upgrades are additive only (see ``_ensure_columns`` and
the Alembic baseline migration).
"""

from __future__ import annotations

import json
import logging
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from sqlalchemy import event, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from config import DEFAULT_SETTINGS, DEFAULT_ZONES
from db.models import (
    AuditLog,
    Base,
    Camera,
    CameraHealth,
    DetectionEvent,
    Incident,
    MonitoringMetric,
    NotificationLog,
    RefreshToken,
    Setting,
    User,
)
from db.session import create_engine_from_url, resolve_database_url
from utils.helpers import now_iso

logger = logging.getLogger(__name__)

INCIDENT_STATUSES = [
    "Open",
    "Acknowledged",
    "Assigned",
    "In Progress",
    "Resolved",
    "Closed",
    "Dismissed",
]


def _parse_ts(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None


class DatabaseManager:
    """Manages persistence for incidents, metrics, settings, users, cameras."""

    def __init__(
        self,
        db_path: Union[Path, str, None] = None,
        database_url: Optional[str] = None,
    ) -> None:
        # Backward compatible: old callers pass a sqlite file path positionally.
        self.database_url = resolve_database_url(db_path, database_url)
        if self.database_url.startswith("sqlite:///"):
            raw = self.database_url[len("sqlite:///"):]
            self.db_path = Path(raw)
            self.dialect = "sqlite"
        else:
            self.db_path = Path("postgresql")
            self.dialect = "postgresql"
        self._engine = create_engine_from_url(self.database_url)
        self._Session = sessionmaker(bind=self._engine, expire_on_commit=False)
        self._lock = threading.RLock()

        if self.dialect == "sqlite":
            @event.listens_for(self._engine, "connect")
            def _sqlite_pragmas(dbapi_conn, _record):  # noqa: ANN001
                try:
                    cur = dbapi_conn.cursor()
                    cur.execute("PRAGMA journal_mode=WAL;")
                    cur.execute("PRAGMA foreign_keys=ON;")
                    cur.close()
                except Exception:
                    pass

        self._conn = None  # legacy attribute kept for introspection compat
        self.init_db()

    # ------------------------------------------------------------------
    def close(self) -> None:
        with self._lock:
            try:
                self._engine.dispose()
            except Exception:
                pass

    def init_db(self) -> None:
        """Create tables if missing; additively add new columns (never drop data)."""
        Base.metadata.create_all(self._engine)
        self._ensure_columns()

    def _ensure_columns(self) -> None:
        """Add any model columns missing from pre-existing tables (SQLite/PG safe)."""
        inspector = inspect(self._engine)
        existing_tables = set(inspector.get_table_names())
        with self._engine.begin() as conn:
            for table in Base.metadata.sorted_tables:
                if table.name not in existing_tables:
                    continue
                have = {c["name"] for c in inspector.get_columns(table.name)}
                for col in table.columns:
                    if col.name not in have:
                        ddl_type = col.type.compile(dialect=self._engine.dialect)
                        conn.execute(
                            text(f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {ddl_type}')
                        )
                        logger.info("Added column %s.%s", table.name, col.name)

    def is_healthy(self) -> bool:
        try:
            with self._engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return True
        except Exception as exc:
            logger.error("Database health check failed: %s", exc)
            return False

    # ------------------------------------------------------------------
    # Incidents
    # ------------------------------------------------------------------
    @staticmethod
    def _incident_to_dict(inc: Incident) -> Dict[str, Any]:
        item = inc.to_dict()
        raw = item.get("measurements_json")
        try:
            item["measurements"] = json.loads(raw) if raw else {}
        except Exception:
            item["measurements"] = {}
        return item

    def insert_incident(
        self,
        incident_type: str,
        severity: str,
        camera_name: str,
        zone_name: str,
        description: str,
        recommended_action: str,
        video_timestamp: Optional[str] = None,
        measurements: Optional[Dict[str, Any]] = None,
        snapshot_path: Optional[str] = None,
        incident_id: Optional[str] = None,
        created_at: Optional[str] = None,
        clip_path: Optional[str] = None,
    ) -> str:
        inc_id = incident_id or (
            f"INC-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:4].upper()}"
        )
        ts = created_at or now_iso()
        with self._lock, self._Session() as session:
            session.add(
                Incident(
                    id=inc_id,
                    incident_type=incident_type,
                    severity=severity,
                    camera_name=camera_name,
                    zone_name=zone_name,
                    created_at=ts,
                    updated_at=ts,
                    video_timestamp=video_timestamp,
                    description=description,
                    measurements_json=json.dumps(measurements or {}),
                    recommended_action=recommended_action,
                    status="Open",
                    snapshot_path=snapshot_path,
                    clip_path=clip_path,
                )
            )
            session.commit()
        return inc_id

    def update_incident_persistence(
        self,
        incident_id: str,
        description: str,
        severity: Optional[str] = None,
        measurements: Optional[Dict[str, Any]] = None,
    ) -> None:
        with self._lock, self._Session() as session:
            inc = session.get(Incident, incident_id)
            if inc is None or inc.status == "Resolved":
                return
            inc.updated_at = now_iso()
            inc.description = description
            if severity:
                inc.severity = severity
            inc.measurements_json = json.dumps(measurements or {})
            session.commit()

    def get_incident(self, incident_id: str) -> Optional[Dict[str, Any]]:
        with self._Session() as session:
            inc = session.get(Incident, incident_id)
            return self._incident_to_dict(inc) if inc else None

    def get_incidents(
        self,
        severity: Optional[str] = None,
        incident_type: Optional[str] = None,
        status: Optional[str] = None,
        assigned_to: Optional[str] = None,
        search: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        limit: int = 500,
    ) -> List[Dict[str, Any]]:
        stmt = select(Incident)
        if severity and severity != "All":
            stmt = stmt.where(Incident.severity == severity)
        if incident_type and incident_type != "All":
            stmt = stmt.where(Incident.incident_type == incident_type)
        if status and status != "All":
            stmt = stmt.where(Incident.status == status)
        if assigned_to:
            stmt = stmt.where(Incident.assigned_to == assigned_to)
        if date_from:
            stmt = stmt.where(Incident.created_at >= date_from)
        if date_to:
            stmt = stmt.where(Incident.created_at <= date_to)
        if search:
            like = f"%{search}%"
            stmt = stmt.where(
                Incident.id.like(like)
                | Incident.description.like(like)
                | Incident.zone_name.like(like)
                | Incident.camera_name.like(like)
            )
        stmt = stmt.order_by(Incident.created_at.desc(), Incident.id.desc()).limit(int(limit))
        with self._Session() as session:
            rows = session.scalars(stmt).all()
            return [self._incident_to_dict(r) for r in rows]

    def acknowledge_incident(self, incident_id: str) -> bool:
        with self._lock, self._Session() as session:
            inc = session.get(Incident, incident_id)
            if inc is None or inc.status != "Open":
                return False
            ts = now_iso()
            inc.status = "Acknowledged"
            inc.acknowledged_at = inc.acknowledged_at or ts
            inc.updated_at = ts
            session.commit()
            return True

    def assign_incident(self, incident_id: str, assigned_to: str) -> bool:
        clean = assigned_to.strip()
        if not clean:
            return False
        with self._lock, self._Session() as session:
            inc = session.get(Incident, incident_id)
            if inc is None or inc.status in ("Resolved", "Closed", "Dismissed"):
                return False
            ts = now_iso()
            inc.assigned_to = clean
            if inc.status in ("Open", "Acknowledged"):
                inc.status = "Assigned"
            inc.acknowledged_at = inc.acknowledged_at or ts
            inc.updated_at = ts
            session.commit()
            return True

    def resolve_incident(self, incident_id: str, resolution_notes: str = "") -> bool:
        with self._lock, self._Session() as session:
            inc = session.get(Incident, incident_id)
            if inc is None:
                return False
            ts = now_iso()
            inc.status = "Resolved"
            inc.acknowledged_at = inc.acknowledged_at or ts
            inc.resolved_at = ts
            inc.updated_at = ts
            inc.resolution_notes = resolution_notes.strip()
            session.commit()
            return True

    def set_incident_status(
        self,
        incident_id: str,
        status: str,
        assigned_to: Optional[str] = None,
        notes: Optional[str] = None,
    ) -> bool:
        """Generic lifecycle transition incl. In Progress / Closed / Dismissed."""
        if status not in INCIDENT_STATUSES:
            return False
        with self._lock, self._Session() as session:
            inc = session.get(Incident, incident_id)
            if inc is None:
                return False
            ts = now_iso()
            inc.status = status
            inc.updated_at = ts
            if status == "Acknowledged":
                inc.acknowledged_at = inc.acknowledged_at or ts
            elif status == "Assigned" and assigned_to:
                inc.assigned_to = assigned_to.strip()
                inc.acknowledged_at = inc.acknowledged_at or ts
            elif status == "In Progress":
                inc.in_progress_at = inc.in_progress_at or ts
            elif status == "Resolved":
                inc.resolved_at = ts
                inc.resolution_notes = (notes or "").strip()
            elif status == "Closed":
                inc.closed_at = ts
                if notes:
                    inc.resolution_notes = notes.strip()
            elif status == "Dismissed":
                inc.dismissed_at = ts
                inc.dismiss_reason = (notes or "").strip()
            session.commit()
            return True

    def dismiss_incident(self, incident_id: str, reason: str = "") -> bool:
        return self.set_incident_status(incident_id, "Dismissed", notes=reason)

    def calculate_response_times(self) -> Dict[str, Optional[float]]:
        ack_durations: List[float] = []
        res_durations: List[float] = []
        for inc in self.get_incidents(limit=1000):
            created = _parse_ts(inc.get("created_at"))
            if created is None:
                continue
            ack = _parse_ts(inc.get("acknowledged_at"))
            if ack:
                ack_durations.append(max(0.0, (ack - created).total_seconds()))
            res = _parse_ts(inc.get("resolved_at"))
            if res:
                res_durations.append(max(0.0, (res - created).total_seconds()))
        return {
            "avg_ack_seconds": (
                round(sum(ack_durations) / len(ack_durations), 2) if ack_durations else None
            ),
            "avg_resolve_seconds": (
                round(sum(res_durations) / len(res_durations), 2) if res_durations else None
            ),
            "acknowledged_count": len(ack_durations),
            "resolved_count": len(res_durations),
        }

    def clear_incidents(self) -> None:
        with self._lock, self._Session() as session:
            for inc in session.scalars(select(Incident)).all():
                session.delete(inc)
            session.commit()

    # ------------------------------------------------------------------
    # Detection events (evidence layer)
    # ------------------------------------------------------------------
    def insert_detection_event(
        self,
        camera_name: str,
        zone_name: Optional[str],
        event_type: str,
        severity: Optional[str] = None,
        confidence: Optional[float] = None,
        measurements: Optional[Dict[str, Any]] = None,
        incident_id: Optional[str] = None,
    ) -> int:
        with self._lock, self._Session() as session:
            ev = DetectionEvent(
                camera_name=camera_name,
                zone_name=zone_name,
                event_type=event_type,
                severity=severity,
                confidence=confidence,
                measurements_json=json.dumps(measurements or {}),
                incident_id=incident_id,
                created_at=now_iso(),
            )
            session.add(ev)
            session.commit()
            session.refresh(ev)
            return int(ev.id)

    def get_detection_events(
        self,
        limit: int = 200,
        event_type: Optional[str] = None,
        zone_name: Optional[str] = None,
        camera_name: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        stmt = select(DetectionEvent)
        if event_type:
            stmt = stmt.where(DetectionEvent.event_type == event_type)
        if zone_name:
            stmt = stmt.where(DetectionEvent.zone_name == zone_name)
        if camera_name:
            stmt = stmt.where(DetectionEvent.camera_name == camera_name)
        stmt = stmt.order_by(DetectionEvent.id.desc()).limit(int(limit))
        with self._Session() as session:
            out = []
            for ev in session.scalars(stmt).all():
                item = ev.to_dict()
                try:
                    item["measurements"] = json.loads(item.get("measurements_json") or "{}")
                except Exception:
                    item["measurements"] = {}
                out.append(item)
            return out

    # ------------------------------------------------------------------
    # Monitoring metrics
    # ------------------------------------------------------------------
    def insert_metric(
        self,
        camera_name: str,
        people_count: int,
        estimated_density: Optional[float],
        motion_intensity: float,
        risk_level: str,
        processing_fps: float,
        timestamp: Optional[str] = None,
    ) -> int:
        with self._lock, self._Session() as session:
            row = MonitoringMetric(
                timestamp=timestamp or now_iso(),
                camera_name=camera_name,
                people_count=int(people_count),
                estimated_density=estimated_density,
                motion_intensity=float(motion_intensity),
                risk_level=risk_level,
                processing_fps=float(processing_fps),
            )
            session.add(row)
            session.commit()
            session.refresh(row)
            return int(row.id)

    def get_metrics(
        self, limit: int = 500, camera_name: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        stmt = select(MonitoringMetric).order_by(MonitoringMetric.id.desc()).limit(int(limit))
        if camera_name:
            stmt = stmt.where(MonitoringMetric.camera_name == camera_name)
        with self._Session() as session:
            rows = [r.to_dict() for r in session.scalars(stmt).all()]
        return list(reversed(rows))

    def clear_metrics(self) -> None:
        with self._lock, self._Session() as session:
            for row in session.scalars(select(MonitoringMetric)).all():
                session.delete(row)
            session.commit()

    # ------------------------------------------------------------------
    # Settings & Zones
    # ------------------------------------------------------------------
    def set_setting(self, key: str, value: Any) -> None:
        with self._lock, self._Session() as session:
            row = session.get(Setting, key)
            if row is None:
                session.add(Setting(setting_key=key, setting_value=json.dumps(value)))
            else:
                row.setting_value = json.dumps(value)
            session.commit()

    def get_setting(self, key: str, default: Any = None) -> Any:
        with self._Session() as session:
            row = session.get(Setting, key)
            if not row:
                return default
            try:
                return json.loads(row.setting_value)
            except Exception:
                return row.setting_value

    def load_all_settings(self) -> Dict[str, Any]:
        merged = dict(DEFAULT_SETTINGS)
        with self._Session() as session:
            rows = session.scalars(select(Setting)).all()
            stored = {r.setting_key: r.setting_value for r in rows}
        for key, raw in stored.items():
            if key == "zones_json":
                continue
            try:
                merged[key] = json.loads(raw)
            except Exception:
                merged[key] = raw
        return merged

    def save_all_settings(self, settings: Dict[str, Any]) -> None:
        with self._lock, self._Session() as session:
            for key, val in settings.items():
                if key == "zones_json":
                    continue
                row = session.get(Setting, key)
                if row is None:
                    session.add(Setting(setting_key=key, setting_value=json.dumps(val)))
                else:
                    row.setting_value = json.dumps(val)
            session.commit()

    def load_zones(self) -> List[Dict[str, Any]]:
        zones = self.get_setting("zones_json", None)
        if isinstance(zones, list) and zones:
            return zones
        return [dict(z) for z in DEFAULT_ZONES]

    def save_zones(self, zones: List[Dict[str, Any]]) -> None:
        self.set_setting("zones_json", zones)

    # ------------------------------------------------------------------
    # Users
    # ------------------------------------------------------------------
    def create_user(self, username: str, password_hash: str, role: str) -> bool:
        try:
            with self._lock, self._Session() as session:
                session.add(
                    User(
                        username=username.strip(),
                        password_hash=password_hash,
                        role=role,
                        created_at=now_iso(),
                        failed_login_count=0,
                    )
                )
                session.commit()
            return True
        except IntegrityError:
            return False

    def get_user(self, username: str) -> Optional[Dict[str, Any]]:
        with self._Session() as session:
            user = session.scalars(
                select(User).where(User.username == username.strip())
            ).first()
            return user.to_dict() if user else None

    def list_users(self) -> List[Dict[str, Any]]:
        with self._Session() as session:
            rows = session.scalars(select(User).order_by(User.id.asc())).all()
            return [
                {
                    "id": r.id,
                    "username": r.username,
                    "role": r.role,
                    "created_at": r.created_at,
                }
                for r in rows
            ]

    def delete_user(self, username: str) -> bool:
        with self._lock, self._Session() as session:
            user = session.scalars(
                select(User).where(User.username == username.strip())
            ).first()
            if user is None:
                return False
            session.delete(user)
            session.commit()
            return True

    def update_user_security(
        self,
        username: str,
        failed_login_count: Optional[int] = None,
        locked_until: Optional[str] = None,
        last_login_at: Optional[str] = None,
        password_hash: Optional[str] = None,
    ) -> bool:
        with self._lock, self._Session() as session:
            user = session.scalars(
                select(User).where(User.username == username.strip())
            ).first()
            if user is None:
                return False
            if failed_login_count is not None:
                user.failed_login_count = int(failed_login_count)
            if locked_until is not None:
                user.locked_until = locked_until or None
            if last_login_at is not None:
                user.last_login_at = last_login_at
            if password_hash is not None:
                user.password_hash = password_hash
                user.password_changed_at = now_iso()
                user.failed_login_count = 0
                user.locked_until = None
            session.commit()
            return True

    # ------------------------------------------------------------------
    # Refresh tokens (hashed, rotating)
    # ------------------------------------------------------------------
    def store_refresh_token(self, username: str, token_hash: str, expires_at: str) -> None:
        with self._lock, self._Session() as session:
            session.add(
                RefreshToken(
                    username=username,
                    token_hash=token_hash,
                    created_at=now_iso(),
                    expires_at=expires_at,
                )
            )
            session.commit()

    def find_refresh_token(self, token_hash: str) -> Optional[Dict[str, Any]]:
        with self._Session() as session:
            row = session.scalars(
                select(RefreshToken).where(RefreshToken.token_hash == token_hash)
            ).first()
            return row.to_dict() if row else None

    def revoke_refresh_token(
        self, token_hash: str, replaced_by_hash: Optional[str] = None
    ) -> bool:
        with self._lock, self._Session() as session:
            row = session.scalars(
                select(RefreshToken).where(RefreshToken.token_hash == token_hash)
            ).first()
            if row is None:
                return False
            row.revoked_at = now_iso()
            if replaced_by_hash:
                row.replaced_by_hash = replaced_by_hash
            session.commit()
            return True

    def revoke_all_refresh_tokens(self, username: str) -> int:
        with self._lock, self._Session() as session:
            rows = session.scalars(
                select(RefreshToken).where(
                    RefreshToken.username == username, RefreshToken.revoked_at.is_(None)
                )
            ).all()
            for row in rows:
                row.revoked_at = now_iso()
            session.commit()
            return len(rows)

    # ------------------------------------------------------------------
    # Cameras & camera health
    # ------------------------------------------------------------------
    def create_camera(self, data: Dict[str, Any]) -> Dict[str, Any]:
        cam_id = str(data.get("id") or uuid.uuid4())
        ts = now_iso()
        with self._lock, self._Session() as session:
            cam = Camera(
                id=cam_id,
                name=str(data["name"]).strip(),
                source_type=str(data.get("source_type", "Sample Video")),
                source_ref=data.get("source_ref"),
                enabled=bool(data.get("enabled", True)),
                status=str(data.get("status", "Offline")),
                created_at=ts,
                updated_at=ts,
            )
            session.add(cam)
            session.commit()
            session.refresh(cam)
            return cam.to_dict()

    def get_camera(self, camera_id: str) -> Optional[Dict[str, Any]]:
        with self._Session() as session:
            cam = session.get(Camera, camera_id)
            return cam.to_dict() if cam else None

    def list_cameras(self) -> List[Dict[str, Any]]:
        with self._Session() as session:
            rows = session.scalars(select(Camera).order_by(Camera.created_at.asc())).all()
            return [r.to_dict() for r in rows]

    def update_camera(self, camera_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        allowed = {"name", "source_type", "source_ref", "enabled", "status",
                   "last_seen_at", "last_fps", "last_latency_ms"}
        with self._lock, self._Session() as session:
            cam = session.get(Camera, camera_id)
            if cam is None:
                return None
            for key, val in updates.items():
                if key in allowed:
                    setattr(cam, key, val)
            cam.updated_at = now_iso()
            session.commit()
            session.refresh(cam)
            return cam.to_dict()

    def delete_camera(self, camera_id: str) -> bool:
        with self._lock, self._Session() as session:
            cam = session.get(Camera, camera_id)
            if cam is None:
                return False
            session.delete(cam)
            session.commit()
            return True

    def record_camera_health(
        self,
        camera_id: str,
        status: str,
        latency_ms: Optional[float] = None,
        fps: Optional[float] = None,
        detail: str = "",
    ) -> None:
        with self._lock, self._Session() as session:
            session.add(
                CameraHealth(
                    camera_id=camera_id,
                    checked_at=now_iso(),
                    status=status,
                    latency_ms=latency_ms,
                    fps=fps,
                    detail=detail,
                )
            )
            cam = session.get(Camera, camera_id)
            if cam is not None:
                cam.status = status
                cam.last_seen_at = now_iso()
                if latency_ms is not None:
                    cam.last_latency_ms = float(latency_ms)
                if fps is not None:
                    cam.last_fps = float(fps)
                cam.updated_at = now_iso()
            session.commit()

    def get_camera_health(self, camera_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        stmt = (
            select(CameraHealth)
            .where(CameraHealth.camera_id == camera_id)
            .order_by(CameraHealth.id.desc())
            .limit(int(limit))
        )
        with self._Session() as session:
            return [r.to_dict() for r in session.scalars(stmt).all()]

    # ------------------------------------------------------------------
    # Notification logs
    # ------------------------------------------------------------------
    def insert_notification_log(
        self,
        incident_id: Optional[str],
        channel: str,
        recipient: str,
        status: str,
        detail: str = "",
        created_at: Optional[str] = None,
    ) -> int:
        with self._lock, self._Session() as session:
            row = NotificationLog(
                incident_id=incident_id,
                channel=channel,
                recipient=recipient,
                status=status,
                detail=detail,
                created_at=created_at or now_iso(),
            )
            session.add(row)
            session.commit()
            session.refresh(row)
            return int(row.id)

    def get_notification_logs(
        self, incident_id: Optional[str] = None, limit: int = 200
    ) -> List[Dict[str, Any]]:
        stmt = select(NotificationLog).order_by(NotificationLog.id.desc()).limit(int(limit))
        if incident_id:
            stmt = stmt.where(NotificationLog.incident_id == incident_id)
        with self._Session() as session:
            return [r.to_dict() for r in session.scalars(stmt).all()]

    # ------------------------------------------------------------------
    # Audit logs
    # ------------------------------------------------------------------
    def insert_audit_log(
        self,
        username: str,
        role: str,
        action: str,
        target: str = "",
        detail: str = "",
        created_at: Optional[str] = None,
    ) -> int:
        with self._lock, self._Session() as session:
            row = AuditLog(
                username=username,
                role=role,
                action=action,
                target=target,
                detail=detail,
                created_at=created_at or now_iso(),
            )
            session.add(row)
            session.commit()
            session.refresh(row)
            return int(row.id)

    def get_audit_logs(self, limit: int = 200) -> List[Dict[str, Any]]:
        stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(int(limit))
        with self._Session() as session:
            return [r.to_dict() for r in session.scalars(stmt).all()]

    # ------------------------------------------------------------------
    # Analytics summary (server-side aggregation over stored rows)
    # ------------------------------------------------------------------
    def get_analytics_summary(
        self,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        camera_name: Optional[str] = None,
        zone_name: Optional[str] = None,
        incident_type: Optional[str] = None,
        severity: Optional[str] = None,
        status: Optional[str] = None,
    ) -> Dict[str, Any]:
        incidents = self.get_incidents(
            severity=severity,
            incident_type=incident_type,
            status=status,
            date_from=date_from,
            date_to=date_to,
            limit=10000,
        )
        if zone_name:
            incidents = [i for i in incidents if i.get("zone_name") == zone_name]
        if camera_name:
            incidents = [i for i in incidents if i.get("camera_name") == camera_name]

        stmt = select(MonitoringMetric)
        if camera_name:
            stmt = stmt.where(MonitoringMetric.camera_name == camera_name)
        if date_from:
            stmt = stmt.where(MonitoringMetric.timestamp >= date_from)
        if date_to:
            stmt = stmt.where(MonitoringMetric.timestamp <= date_to)
        stmt = stmt.order_by(MonitoringMetric.id.asc())
        with self._Session() as session:
            metrics = [r.to_dict() for r in session.scalars(stmt).all()]

        def _counts(key: str) -> Dict[str, int]:
            out: Dict[str, int] = {}
            for row in incidents:
                out[str(row.get(key))] = out.get(str(row.get(key)), 0) + 1
            return out

        people = [int(m["people_count"]) for m in metrics]
        return {
            "generated_at": now_iso(),
            "filters": {
                "date_from": date_from,
                "date_to": date_to,
                "camera_name": camera_name,
                "zone_name": zone_name,
                "incident_type": incident_type,
                "severity": severity,
                "status": status,
            },
            "incidents_total": len(incidents),
            "incidents_by_status": _counts("status"),
            "incidents_by_severity": _counts("severity"),
            "incidents_by_type": _counts("incident_type"),
            "incidents_by_zone": _counts("zone_name"),
            "metrics_count": len(metrics),
            "peak_people_count": max(people) if people else None,
            "avg_people_count": round(sum(people) / len(people), 2) if people else None,
            "response_times": self.calculate_response_times(),
            "note": "Aggregated from stored incidents/monitoring_metrics only; "
            "null means no recorded data for the filter (not zero activity).",
        }
