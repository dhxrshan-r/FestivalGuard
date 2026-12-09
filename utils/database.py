"""Thread-safe SQLite database layer for FestivalGuard AI."""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from config import DB_PATH, DEFAULT_SETTINGS, DEFAULT_ZONES
from utils.helpers import now_iso

logger = logging.getLogger(__name__)


class DatabaseManager:
    """Manages SQLite persistence for incidents, metrics, settings, and users."""

    def __init__(self, db_path: Path | str = DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self.db_path),
            check_same_thread=False,
            timeout=30.0,
        )
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute("PRAGMA foreign_keys=ON;")
        self.init_db()

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass

    def init_db(self) -> None:
        """Create required tables if they do not exist."""
        with self._lock:
            cur = self._conn.cursor()
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS incidents (
                    id TEXT PRIMARY KEY,
                    incident_type TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    camera_name TEXT NOT NULL,
                    zone_name TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT,
                    video_timestamp TEXT,
                    description TEXT NOT NULL,
                    measurements_json TEXT,
                    recommended_action TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'Open',
                    snapshot_path TEXT,
                    assigned_to TEXT,
                    acknowledged_at TEXT,
                    resolved_at TEXT,
                    resolution_notes TEXT
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS monitoring_metrics (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    camera_name TEXT NOT NULL,
                    people_count INTEGER NOT NULL,
                    estimated_density REAL,
                    motion_intensity REAL NOT NULL,
                    risk_level TEXT NOT NULL,
                    processing_fps REAL NOT NULL
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    setting_key TEXT PRIMARY KEY,
                    setting_value TEXT NOT NULL
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS notification_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    incident_id TEXT,
                    channel TEXT NOT NULL,
                    recipient TEXT NOT NULL,
                    status TEXT NOT NULL,
                    detail TEXT,
                    created_at TEXT NOT NULL
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL,
                    role TEXT NOT NULL,
                    action TEXT NOT NULL,
                    target TEXT,
                    detail TEXT,
                    created_at TEXT NOT NULL
                );
                """
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_incidents_created ON incidents(created_at DESC);"
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_incidents_status ON incidents(status);"
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_metrics_ts ON monitoring_metrics(id DESC);"
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_notif_incident ON notification_logs(incident_id, id DESC);"
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_logs(id DESC);"
            )
            self._conn.commit()

    def is_healthy(self) -> bool:
        """Return True if database responds to a lightweight query."""
        try:
            with self._lock:
                self._conn.execute("SELECT 1;").fetchone()
            return True
        except Exception as exc:
            logger.error("Database health check failed: %s", exc)
            return False

    # ------------------------------------------------------------------
    # Incidents
    # ------------------------------------------------------------------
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
    ) -> str:
        """Insert a new safety incident and return its unique incident ID."""
        inc_id = incident_id or (
            f"INC-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:4].upper()}"
        )
        ts = created_at or now_iso()
        meas_json = json.dumps(measurements or {})
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO incidents (
                    id, incident_type, severity, camera_name, zone_name,
                    created_at, updated_at, video_timestamp, description,
                    measurements_json, recommended_action, status, snapshot_path
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Open', ?);
                """,
                (
                    inc_id,
                    incident_type,
                    severity,
                    camera_name,
                    zone_name,
                    ts,
                    ts,
                    video_timestamp,
                    description,
                    meas_json,
                    recommended_action,
                    snapshot_path,
                ),
            )
            self._conn.commit()
        return inc_id

    def update_incident_persistence(
        self,
        incident_id: str,
        description: str,
        severity: Optional[str] = None,
        measurements: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Update an existing open incident when the underlying condition persists."""
        ts = now_iso()
        meas_json = json.dumps(measurements or {})
        with self._lock:
            if severity:
                self._conn.execute(
                    """
                    UPDATE incidents
                    SET updated_at = ?, description = ?, severity = ?, measurements_json = ?
                    WHERE id = ? AND status != 'Resolved';
                    """,
                    (ts, description, severity, meas_json, incident_id),
                )
            else:
                self._conn.execute(
                    """
                    UPDATE incidents
                    SET updated_at = ?, description = ?, measurements_json = ?
                    WHERE id = ? AND status != 'Resolved';
                    """,
                    (ts, description, meas_json, incident_id),
                )
            self._conn.commit()

    def get_incident(self, incident_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve a single incident by ID."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM incidents WHERE id = ?;", (incident_id,)
            ).fetchone()
        return self._row_to_incident(row) if row else None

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
        """Query incidents with optional parameterized filters."""
        clauses: List[str] = []
        params: List[Any] = []

        if severity and severity != "All":
            clauses.append("severity = ?")
            params.append(severity)
        if incident_type and incident_type != "All":
            clauses.append("incident_type = ?")
            params.append(incident_type)
        if status and status != "All":
            clauses.append("status = ?")
            params.append(status)
        if assigned_to:
            clauses.append("assigned_to = ?")
            params.append(assigned_to)
        if date_from:
            clauses.append("created_at >= ?")
            params.append(date_from)
        if date_to:
            clauses.append("created_at <= ?")
            params.append(date_to)
        if search:
            clauses.append(
                "(id LIKE ? OR description LIKE ? OR zone_name LIKE ? OR camera_name LIKE ?)"
            )
            like = f"%{search}%"
            params.extend([like, like, like, like])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM incidents {where_sql} ORDER BY created_at DESC LIMIT ?;"
        params.append(int(limit))

        with self._lock:
            rows = self._conn.execute(sql, tuple(params)).fetchall()
        return [self._row_to_incident(r) for r in rows]

    def acknowledge_incident(self, incident_id: str) -> bool:
        """Transition an incident to Acknowledged and record timestamp."""
        ts = now_iso()
        with self._lock:
            cur = self._conn.execute(
                """
                UPDATE incidents
                SET status = 'Acknowledged',
                    acknowledged_at = COALESCE(acknowledged_at, ?),
                    updated_at = ?
                WHERE id = ? AND status = 'Open';
                """,
                (ts, ts, incident_id),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def assign_incident(self, incident_id: str, assigned_to: str) -> bool:
        """Assign an incident to an operator or volunteer."""
        ts = now_iso()
        clean_assignee = assigned_to.strip()
        if not clean_assignee:
            return False
        with self._lock:
            cur = self._conn.execute(
                """
                UPDATE incidents
                SET assigned_to = ?,
                    status = CASE WHEN status IN ('Open', 'Acknowledged') THEN 'Assigned' ELSE status END,
                    acknowledged_at = COALESCE(acknowledged_at, ?),
                    updated_at = ?
                WHERE id = ? AND status != 'Resolved';
                """,
                (clean_assignee, ts, ts, incident_id),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def resolve_incident(self, incident_id: str, resolution_notes: str = "") -> bool:
        """Resolve an incident and record resolution timestamp and notes."""
        ts = now_iso()
        with self._lock:
            cur = self._conn.execute(
                """
                UPDATE incidents
                SET status = 'Resolved',
                    acknowledged_at = COALESCE(acknowledged_at, ?),
                    resolved_at = ?,
                    updated_at = ?,
                    resolution_notes = ?
                WHERE id = ?;
                """,
                (ts, ts, ts, resolution_notes.strip(), incident_id),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def calculate_response_times(self) -> Dict[str, Optional[float]]:
        """Compute average acknowledgement and resolution times in seconds."""
        incidents = self.get_incidents(limit=1000)
        ack_durations: List[float] = []
        res_durations: List[float] = []

        for inc in incidents:
            try:
                created = datetime.strptime(inc["created_at"], "%Y-%m-%d %H:%M:%S")
            except Exception:
                continue
            if inc.get("acknowledged_at"):
                try:
                    ack = datetime.strptime(inc["acknowledged_at"], "%Y-%m-%d %H:%M:%S")
                    ack_durations.append(max(0.0, (ack - created).total_seconds()))
                except Exception:
                    pass
            if inc.get("resolved_at"):
                try:
                    res = datetime.strptime(inc["resolved_at"], "%Y-%m-%d %H:%M:%S")
                    res_durations.append(max(0.0, (res - created).total_seconds()))
                except Exception:
                    pass

        return {
            "avg_ack_seconds": (
                round(sum(ack_durations) / len(ack_durations), 2)
                if ack_durations
                else None
            ),
            "avg_resolve_seconds": (
                round(sum(res_durations) / len(res_durations), 2)
                if res_durations
                else None
            ),
            "acknowledged_count": len(ack_durations),
            "resolved_count": len(res_durations),
        }

    def clear_incidents(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM incidents;")
            self._conn.commit()

    @staticmethod
    def _row_to_incident(row: sqlite3.Row) -> Dict[str, Any]:
        item = dict(row)
        raw_meas = item.get("measurements_json")
        try:
            item["measurements"] = json.loads(raw_meas) if raw_meas else {}
        except Exception:
            item["measurements"] = {}
        return item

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
        """Record a monitoring telemetry point."""
        ts = timestamp or now_iso()
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO monitoring_metrics (
                    timestamp, camera_name, people_count,
                    estimated_density, motion_intensity, risk_level, processing_fps
                ) VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    ts,
                    camera_name,
                    int(people_count),
                    estimated_density,
                    float(motion_intensity),
                    risk_level,
                    float(processing_fps),
                ),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def get_metrics(
        self, limit: int = 500, camera_name: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Retrieve recent monitoring metrics ordered chronologically."""
        with self._lock:
            if camera_name:
                rows = self._conn.execute(
                    """
                    SELECT * FROM monitoring_metrics
                    WHERE camera_name = ?
                    ORDER BY id DESC LIMIT ?;
                    """,
                    (camera_name, int(limit)),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM monitoring_metrics ORDER BY id DESC LIMIT ?;",
                    (int(limit),),
                ).fetchall()
        return [dict(r) for r in reversed(rows)]

    def clear_metrics(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM monitoring_metrics;")
            self._conn.commit()

    # ------------------------------------------------------------------
    # Settings & Zones
    # ------------------------------------------------------------------
    def set_setting(self, key: str, value: Any) -> None:
        serialized = json.dumps(value)
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO settings (setting_key, setting_value)
                VALUES (?, ?)
                ON CONFLICT(setting_key) DO UPDATE SET setting_value = excluded.setting_value;
                """,
                (key, serialized),
            )
            self._conn.commit()

    def get_setting(self, key: str, default: Any = None) -> Any:
        with self._lock:
            row = self._conn.execute(
                "SELECT setting_value FROM settings WHERE setting_key = ?;", (key,)
            ).fetchone()
        if not row:
            return default
        try:
            return json.loads(row["setting_value"])
        except Exception:
            return row["setting_value"]

    def load_all_settings(self) -> Dict[str, Any]:
        merged = dict(DEFAULT_SETTINGS)
        with self._lock:
            rows = self._conn.execute("SELECT setting_key, setting_value FROM settings;").fetchall()
        for row in rows:
            key = row["setting_key"]
            if key == "zones_json":
                continue
            try:
                merged[key] = json.loads(row["setting_value"])
            except Exception:
                merged[key] = row["setting_value"]
        return merged

    def save_all_settings(self, settings: Dict[str, Any]) -> None:
        with self._lock:
            for key, val in settings.items():
                if key == "zones_json":
                    continue
                self._conn.execute(
                    """
                    INSERT INTO settings (setting_key, setting_value)
                    VALUES (?, ?)
                    ON CONFLICT(setting_key) DO UPDATE SET setting_value = excluded.setting_value;
                    """,
                    (key, json.dumps(val)),
                )
            self._conn.commit()

    def load_zones(self) -> List[Dict[str, Any]]:
        zones = self.get_setting("zones_json", None)
        if isinstance(zones, list) and zones:
            return zones
        return [dict(z) for z in DEFAULT_ZONES]

    def save_zones(self, zones: List[Dict[str, Any]]) -> None:
        self.set_setting("zones_json", zones)

    # ------------------------------------------------------------------
    # Users (lightweight local authentication)
    # ------------------------------------------------------------------
    def create_user(self, username: str, password_hash: str, role: str) -> bool:
        try:
            with self._lock:
                self._conn.execute(
                    """
                    INSERT INTO users (username, password_hash, role, created_at)
                    VALUES (?, ?, ?, ?);
                    """,
                    (username.strip(), password_hash, role, now_iso()),
                )
                self._conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def get_user(self, username: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM users WHERE username = ?;", (username.strip(),)
            ).fetchone()
        return dict(row) if row else None

    def list_users(self) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, username, role, created_at FROM users ORDER BY id ASC;"
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_user(self, username: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM users WHERE username = ?;", (username.strip(),)
            )
            self._conn.commit()
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Notification delivery logs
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
        """Record an outbound alert notification attempt."""
        ts = created_at or now_iso()
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO notification_logs (
                    incident_id, channel, recipient, status, detail, created_at
                ) VALUES (?, ?, ?, ?, ?, ?);
                """,
                (incident_id, channel, recipient, status, detail, ts),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def get_notification_logs(
        self, incident_id: Optional[str] = None, limit: int = 200
    ) -> List[Dict[str, Any]]:
        """Retrieve recent notification delivery logs."""
        with self._lock:
            if incident_id:
                rows = self._conn.execute(
                    """
                    SELECT * FROM notification_logs
                    WHERE incident_id = ?
                    ORDER BY id DESC LIMIT ?;
                    """,
                    (incident_id, int(limit)),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM notification_logs ORDER BY id DESC LIMIT ?;",
                    (int(limit),),
                ).fetchall()
        return [dict(r) for r in rows]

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
        """Record an authenticated user action in the audit trail."""
        ts = created_at or now_iso()
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO audit_logs (username, role, action, target, detail, created_at)
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (username, role, action, target, detail, ts),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def get_audit_logs(self, limit: int = 200) -> List[Dict[str, Any]]:
        """Retrieve recent security and operational audit trail entries."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?;",
                (int(limit),),
            ).fetchall()
        return [dict(r) for r in rows]
