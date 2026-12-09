# Database Schema (Option B: SQLite dev → PostgreSQL production)

Engine/session: `db/session.py` (`DATABASE_URL` → `resolve_database_url()`).
Models: `db/models.py`. Migrations: `migrations/` (Alembic, baseline `0001` is
additive/idempotent — creates missing tables/columns, never drops data).
Access layer: `utils/database.py:DatabaseManager` (API preserved from the
pre-SQLAlchemy sqlite3 implementation; Streamlit + tests depend on it).

| Table | Purpose | Key fields |
|---|---|---|
| `incidents` | Alerts/incidents lifecycle | id (INC-…), type, severity, camera/zone, timestamps (created/ack/resolved/closed/dismissed/in-progress), status, assigned_to, snapshot_path, measurements_json |
| `monitoring_metrics` | Telemetry time series | timestamp, camera, people_count, estimated_density, motion_intensity, risk_level, processing_fps |
| `settings` | Key/value config (incl. `zones_json`) | setting_key PK, setting_value (JSON text) |
| `users` | Accounts + lockout state | username unique, password_hash (Argon2id; legacy bcrypt verifies), role, failed_login_count, locked_until, last_login_at |
| `refresh_tokens` | Rotating refresh tokens | token_hash (SHA-256, raw token never stored), username, expires_at, revoked_at, replaced_by_hash |
| `cameras` | Camera registry | id, name unique, source_type, source_ref (server-side only; masked in APIs), enabled, status, last_seen/fps/latency |
| `camera_health` | Connection-test history | camera_id FK, checked_at, status, latency_ms, fps, detail |
| `detection_events` | Evidence rows for emitted alerts | camera/zone, event_type, severity, measurements_json, incident_id |
| `audit_logs` | Security/ops audit trail | username, role, action, target, detail, created_at |
| `notification_logs` | Outbound channel attempts | incident_id, channel, recipient, status, detail |

Timestamps are ISO strings (`YYYY-MM-DD HH:MM:SS`, local) for back-compat with
existing rows. Indexes: incidents(created_at,status), metrics(id),
events(created_at,type), notif(incident_id,id), audit(id).

Migration: `.\.venv\Scripts\python.exe -m alembic upgrade head`.
PostgreSQL: set `DATABASE_URL=postgresql+psycopg://…` (psycopg[binary] in
requirements); same models/migrations apply. Live-PG verification pending a
local PostgreSQL server (see tracker blockers) — do not claim it verified.
