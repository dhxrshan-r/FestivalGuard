# Project Audit — AI-Powered Festival Safety Monitor

Audit date: 2026-12-09 (Build session, after plan approval). Method: direct file
inspection + executed baseline (`pytest tests/ -q` → **21 passed**, 20.25s, one
starlette DeprecationWarning). No feature below is marked verified from docs alone;
`README.md` claims (13 tests) and `docs/implementation_status.md` (10 tests) are stale.

## Environment (verified)

- Python 3.10.11 (`.venv`), Node v24.14.1, npm 11.11.0, Windows.
- `psql` not found; PostgreSQL server not available locally (see tracker: Option B).
- Git: branch `main`, clean at audit start, remote `dhxrshan-r/FestivalGuard.git`.
- Installed (added this session): alembic 1.20.1, argon2-cffi 25.1.0, psycopg 3.3.10,
  ruff 0.17.6, SQLAlchemy 2.0.54 (previously only transitive via Flask-SQLAlchemy).

## Inventory (verified by execution)

- Existing DB `data/festivalguard.db` (SQLite): incidents=72, monitoring_metrics=1052,
  settings=46, users=3, audit_logs=63, notification_logs=0. **Must be preserved.**
- Models in `models/`: `yolov8n.pt` 6.25 MB, `yolov8n-pose.pt` 6.52 MB,
  `csrnet_festival_smoke.pth` 3.78 MB (26 tensors, lightweight CSRNet),
  `csrnet_shanghaitech_best.pth` 3.78 MB (26 tensors). CSRNet was **not wired into
  runtime** (notebook only) at audit time.
- Dataset `datasets/festival_crowd/`: 716 `.jpg` + 716 `.mat` (ShanghaiTech-style
  pairs under `images/{train,val}/…`, `labels/{train,val}/…`).
- Sample video: `sample_videos/demo_festival_clip.mp4` — 640×480, 12 fps, 96 frames (8 s).
  No 15-scenario manifest exists yet.
- Tests: 7 files in `tests/` (alert engine, API, startup/worker, database+reports+YOLO,
  notifier, risk engine, zone manager). No frontend tests, no ESLint config.
- Frontend: React 18 + Vite 6 + MUI 6, 8 pages, `frontend/src/theme.js`,
  `frontend/src/api/client.js` (Axios + token interceptor). Sidebar was **white**, not navy.
- Legacy Streamlit: `app.py` + `dashboard/` (7 pages) — **frozen** per user decision.

## Findings table

| Module | Existing implementation | Verification result | Issue | Required improvement | Priority | Status |
|---|---|---|---|---|---|---|
| DB layer | Raw `sqlite3` in `utils/database.py` (653 lines), tables created in code | 21 tests pass; live DB has data | No SQLAlchemy/Alembic/`DATABASE_URL`; PostgreSQL impossible | SQLAlchemy models (SQLite+PG portable), Alembic baseline migration, `DATABASE_URL`, preserve records | P1 | IN PROGRESS (M1) |
| Auth | HS256 JWT (hand-rolled HMAC in `api/security.py`), bcrypt, RBAC in `utils/auth.py`, audit logs | API tests pass | `.env.example` defaults `admin/admin` etc. + `change-me` secret; no throttling, logout/revocation, refresh rotation, password change; tokens survive password change | Argon2id hashing (verify legacy bcrypt), login throttling + failed-login audit, `jti` + logout revocation, refresh-token rotation, password change, remove default creds | P0/P1 | PLANNED (M2) |
| API | `api/main.py` 941 lines, ~39 routes, MJPEG + WS telemetry, upload, zones/settings/incidents/reports | TestClient tests pass | Monolith; no cameras/datasets/models/analytics route groups; settings accepts arbitrary dict keys unvalidated | Add route groups, validate settings keys/values, keep existing routes compatible | P1/P2 | PLANNED |
| Zones | Rectangles only (`core/zone_manager.py`), bottom-center membership, draft density (count/area) | Zone tests pass | No polygons; `people/m²` shown from uncalibrated area | Optional polygon ROI + point-in-polygon, `zone_type`, `expected_direction_deg`, max-count thresholds; label uncalibrated density | P1 | PLANNED (M3) |
| Cameras/video | Single `VideoProcessor` thread, file/webcam/RTSP start, bounded by frame skip; no camera registry | Worker lifecycle test passes | No camera CRUD/health/test-connection; single active stream | Camera registry in DB + API (test connection = verified frame), health records, multi-camera registry UI; simultaneous inference documented as limited | P1/P2 | PLANNED (M3/M9) |
| Person detection/tracking | YOLOv8n + ByteTrack via Ultralytics (`detection/crowd_detector.py`) | Real-image/video tests pass | Entry/exit & unique-track metrics not surfaced | Surface current/unique/entry/exit counts from tracker state | P2 | PLANNED (M4) |
| Crowd density | Count/area heuristic + detection heatmap | Tests pass | CSRNet weights present but unused; smoke weights may be near-untrained | Wire CSRNet (load-verified, finite output, labelled experimental with measured ShanghaiTech MAE/RMSE from eval script), degrade honestly when unavailable | P1/P2 | PLANNED (M4/M7) |
| Pathway/fall | PathwayDetector (occupancy+overlap+persistence); FallDetector 5-cue pose + persistence | Risk tests pass | Exit blockage not distinguished from walkway; no explicit state-machine labels | `zone_type` emergency-exit severity bump; fall state labels in telemetry | P2 | PLANNED (M4) |
| Motion | Farneback surge vs rolling baseline + persistence | Tests pass | No counter-flow, no bottleneck, no expected-direction comparison | Zone dominant-direction vs configured expected; gate occupancy↑+speed↓ bottleneck evaluator | P1 | PLANNED (M4) |
| Risk/alerts | `RiskEngine` aggregation; `AlertEngine` persistence/cooldown/dedup/snapshots | Tests pass | No counter-flow/bottleneck alert types; heuristic scores presented without provenance | Add event types + recommended actions; measurements carry evidence; human confirmation remains mandatory | P1/P2 | PLANNED (M5) |
| Incidents | Open→Acknowledged→Assigned→Resolved, notes, response times, volunteer scoping | Tests pass | No IN_PROGRESS/CLOSED/DISMISSED, no timeline/notes history | Add statuses + status endpoint + dismissal reason (backward compatible) | P2 | PLANNED (M5) |
| Frontend | 7 nav pages + login, light theme, white sidebar | Build unverified at audit | Prompt design: navy sidebar; no Cameras/Datasets/Models/Audit pages; nav not permission-filtered | Navy sidebar, permission-based nav, new pages backed by real APIs, remove dead controls | P2 | PLANNED (M6) |
| Analytics/reports | `/api/metrics`, PDF + 2 CSV endpoints, ReportLab | Tests pass | No filterable analytics summary; one report type | `/api/analytics/summary` with date/camera/zone/type/severity filters; keep PDF | P2 | PLANNED (M7) |
| Datasets/models | 716 pairs on disk; models on disk; no API/UI | Inventory only | No manifest, validation, splits, registry endpoints | Read-only registry APIs + validation script + manifests (no downloads/training w/o approval) | P2 | PLANNED (M7) |
| Tests/CI | 21 backend tests | Executed: pass | No frontend tests/lint; no verify script | Ruff config, new unit/API tests, `scripts/verify_project.ps1` | P2 | PLANNED (M8/M9) |
| Legacy Streamlit | `app.py`+`dashboard/` share core/detection | Import test passes | — | Frozen; no enhancements; must keep importing after refactors | P3 | FROZEN |

Priorities: P0 = cannot function / critical security; P1 = core requirement missing;
P2 = functional improvement; P3 = optional.
