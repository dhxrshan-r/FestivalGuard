"""Declarative SQLAlchemy models.

Portable across SQLite (local development) and PostgreSQL (production):
only standard types (String/Text/Integer/Float/Boolean/DateTime) are used.
Timestamps are stored as timezone-naive ISO strings ("YYYY-MM-DD HH:MM:SS")
via ``utils.helpers.now_iso`` for backward compatibility with existing rows.
"""

from __future__ import annotations

from typing import Any, Dict

from sqlalchemy import (
    Boolean,
    Column,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


def _to_dict(obj: Any) -> Dict[str, Any]:
    return {c.name: getattr(obj, c.name) for c in obj.__table__.columns}


class Incident(Base):
    __tablename__ = "incidents"

    id = Column(String(64), primary_key=True)
    incident_type = Column(String(64), nullable=False)
    severity = Column(String(32), nullable=False)
    camera_name = Column(String(128), nullable=False)
    zone_name = Column(String(128), nullable=False)
    created_at = Column(String(32), nullable=False)
    updated_at = Column(String(32))
    video_timestamp = Column(String(32))
    description = Column(Text, nullable=False)
    measurements_json = Column(Text)
    recommended_action = Column(Text, nullable=False)
    status = Column(String(32), nullable=False, default="Open")
    snapshot_path = Column(String(512))
    clip_path = Column(String(512))
    assigned_to = Column(String(128))
    acknowledged_at = Column(String(32))
    resolved_at = Column(String(32))
    resolution_notes = Column(Text)
    # M5 additions (additive; Alembic 0002 / _ensure_columns)
    in_progress_at = Column(String(32))
    closed_at = Column(String(32))
    dismissed_at = Column(String(32))
    dismiss_reason = Column(Text)

    __table_args__ = (
        Index("idx_incidents_created", "created_at"),
        Index("idx_incidents_status", "status"),
    )

    def to_dict(self) -> Dict[str, Any]:
        return _to_dict(self)


class MonitoringMetric(Base):
    __tablename__ = "monitoring_metrics"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(String(32), nullable=False)
    camera_name = Column(String(128), nullable=False)
    people_count = Column(Integer, nullable=False)
    estimated_density = Column(Float)
    motion_intensity = Column(Float, nullable=False)
    risk_level = Column(String(32), nullable=False)
    processing_fps = Column(Float, nullable=False)

    __table_args__ = (Index("idx_metrics_ts", "id"),)

    def to_dict(self) -> Dict[str, Any]:
        return _to_dict(self)


class Setting(Base):
    __tablename__ = "settings"

    setting_key = Column(String(128), primary_key=True)
    setting_value = Column(Text, nullable=False)

    def to_dict(self) -> Dict[str, Any]:
        return _to_dict(self)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String(64), unique=True, nullable=False)
    password_hash = Column(Text, nullable=False)
    role = Column(String(64), nullable=False)
    created_at = Column(String(32), nullable=False)
    # M2 security fields (additive)
    failed_login_count = Column(Integer, nullable=False, default=0)
    locked_until = Column(String(32))
    last_login_at = Column(String(32))
    password_changed_at = Column(String(32))

    def to_dict(self) -> Dict[str, Any]:
        return _to_dict(self)


class NotificationLog(Base):
    __tablename__ = "notification_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    incident_id = Column(String(64))
    channel = Column(String(64), nullable=False)
    recipient = Column(String(512), nullable=False)
    status = Column(String(32), nullable=False)
    detail = Column(Text)
    created_at = Column(String(32), nullable=False)

    __table_args__ = (Index("idx_notif_incident", "incident_id", "id"),)

    def to_dict(self) -> Dict[str, Any]:
        return _to_dict(self)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String(128), nullable=False)
    role = Column(String(64), nullable=False)
    action = Column(String(64), nullable=False)
    target = Column(String(512))
    detail = Column(Text)
    created_at = Column(String(32), nullable=False)

    __table_args__ = (Index("idx_audit_created", "id"),)

    def to_dict(self) -> Dict[str, Any]:
        return _to_dict(self)


class RefreshToken(Base):
    """Hashed refresh tokens with rotation lineage (never store raw tokens)."""

    __tablename__ = "refresh_tokens"

    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String(128), nullable=False)
    token_hash = Column(String(128), unique=True, nullable=False)
    created_at = Column(String(32), nullable=False)
    expires_at = Column(String(32), nullable=False)
    revoked_at = Column(String(32))
    replaced_by_hash = Column(String(128))

    def to_dict(self) -> Dict[str, Any]:
        return _to_dict(self)


class Camera(Base):
    __tablename__ = "cameras"

    id = Column(String(36), primary_key=True)
    name = Column(String(128), unique=True, nullable=False)
    source_type = Column(String(64), nullable=False, default="Sample Video")
    # May contain credentials for RTSP URLs: stored server-side only, masked in APIs.
    source_ref = Column(Text)
    enabled = Column(Boolean, nullable=False, default=True)
    status = Column(String(32), nullable=False, default="Offline")
    last_seen_at = Column(String(32))
    last_fps = Column(Float)
    last_latency_ms = Column(Float)
    created_at = Column(String(32), nullable=False)
    updated_at = Column(String(32))

    def to_dict(self) -> Dict[str, Any]:
        return _to_dict(self)


class CameraHealth(Base):
    __tablename__ = "camera_health"

    id = Column(Integer, primary_key=True, autoincrement=True)
    camera_id = Column(String(36), ForeignKey("cameras.id"), nullable=False)
    checked_at = Column(String(32), nullable=False)
    status = Column(String(32), nullable=False)
    latency_ms = Column(Float)
    fps = Column(Float)
    detail = Column(Text)

    def to_dict(self) -> Dict[str, Any]:
        return _to_dict(self)


class DetectionEvent(Base):
    """Validated detection events (evidence layer below alerts/incidents)."""

    __tablename__ = "detection_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    camera_name = Column(String(128), nullable=False)
    zone_name = Column(String(128))
    event_type = Column(String(64), nullable=False)
    severity = Column(String(32))
    confidence = Column(Float)
    measurements_json = Column(Text)
    incident_id = Column(String(64))
    created_at = Column(String(32), nullable=False)

    __table_args__ = (
        Index("idx_events_created", "created_at"),
        Index("idx_events_type", "event_type"),
    )

    def to_dict(self) -> Dict[str, Any]:
        return _to_dict(self)
