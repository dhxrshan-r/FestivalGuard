# API Contract (FastAPI, `api/main.py:create_app`)

Auth: `Authorization: Bearer <JWT>` (access token; `jti` revocable on logout /
password change). Refresh: rotating token via `/api/auth/refresh` (hash stored
server-side; reuse revokes the family). Stream/WS endpoints also accept
`?token=` for `<img>`/WebSocket use. All state-changing routes are
permission-checked server-side; frontend hiding is cosmetic only.

## Auth & users
| Route | Permission | Notes |
|---|---|---|
| `GET /api/auth/status` | public | `{has_users, roles, app_name, app_version}` |
| `POST /api/auth/bootstrap-admin` | public (only when no users exist) | 409 afterwards |
| `POST /api/auth/login` | public | 423 + `Retry-After` when locked out; returns access+refresh |
| `POST /api/auth/refresh` | refresh token | rotation; reuse ⇒ 401 + family revocation |
| `POST /api/auth/logout` | any user | revokes access jti + optional refresh token |
| `POST /api/auth/change-password` | any user | verifies current, ≥8 chars, revokes refresh tokens |
| `GET /api/auth/me` | any user | `{username, role, permissions}` |
| `GET/POST/DELETE /api/users[/{username}]` | `manage_users` | roles: Admin / Control Room Operator / Field Volunteer |
| `GET /api/audit-logs?limit=` | `view_audit_logs` (Admin) | newest first |

## Monitoring & cameras
- `GET /api/monitoring/samples|status`, `POST /api/monitoring/start|upload|stop|reset|pause|resume|replay|seek|playback` (`monitor_video`), `GET /api/monitoring/source-video|frame.jpg|stream.mjpg` (token query), `WS /api/ws/telemetry?token=` (snapshot JSON every ~0.4 s).
- Cameras: `GET/POST /api/cameras`, `GET/PUT/DELETE /api/cameras/{id}`, `POST …/test-connection` (Online only after a verified frame; 6 s probe timeout), `GET …/health`, `POST …/start-monitoring|stop-monitoring`. Responses mask `source_ref` credentials (`source_ref_masked`).

## Zones/settings/incidents/analytics
- `GET/PUT /api/zones` (`configure_settings` for PUT). Zone: rectangle x1..y2 plus optional `polygon` (≥3 normalized points), `zone_type`, `expected_direction_deg`, `max_people`, `area_sqm` (null → density unconfigured; count/occupancy used).
- `GET/PUT /api/settings` — PUT validates keys against `DEFAULT_SETTINGS` whitelist + numeric ranges + density ordering (400 on violation); returns `notification_readiness`.
- `GET /api/incidents?severity=&incident_type=&status=&search=&limit=` (volunteers scoped to assigned), `POST /{id}/acknowledge|assign|resolve|status|dismiss|notify`. Statuses: Open, Acknowledged, Assigned, In Progress, Resolved, Closed, Dismissed.
- `GET /api/metrics?limit=`; `GET /api/analytics/summary?date_from&date_to&camera_name&zone_name&incident_type&severity&status`; `GET /api/analytics/events`.
- `GET /api/datasets`, `GET /api/models` — live disk registries (counts/sizes; never fabricated accuracy).
- Reports: `GET /api/reports/pdf`, `/api/reports/incidents.csv`, `/api/reports/metrics.csv` (`export_reports`).
- Health: `GET /healthz` (public liveness), `GET /api/health` (auth; DB dialect, models, stream counters, RAM via psutil).

Errors are FastAPI structured responses (`{"detail": ...}`) with proper status codes (400 validation, 401 auth, 403 permission, 404 missing, 409 conflict, 423 lockout).
