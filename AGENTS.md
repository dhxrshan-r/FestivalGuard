# AGENTS.md — AI-Powered Festival Safety Monitor (FestivalGuard AI)

Read `docs/implementation_tracker.md` and `docs/SESSION_HANDOFF.md` before changes.
Requirement source of truth: original PDF (functional reqs 1–7) via `docs/project_audit.md`.

## Architecture (evolved in place — do not restructure gratuitously)

- `api/main.py` — FastAPI app factory `create_app(...)`; mounts React `frontend/dist` if built.
- `api/security.py` — hand-rolled HS256 JWT (with `jti`), bearer scheme, RBAC dependency factory.
- `api/schemas.py` — Pydantic request models.
- `core/` — `model_manager.py` (YOLO lazy load, device), `risk_engine.py`, `alert_engine.py`,
  `zone_manager.py` (zones/density), `notifier.py` (SMTP/webhook/Twilio, env-only secrets).
- `detection/` — `video_processor.py` (background thread over `VideoCapture`, calls modules in
  `process_single_frame`), `crowd_detector.py` (YOLO+ByteTrack), `fall_detector.py` (pose cues),
  `motion_detector.py` (Farneback), `pathway_detector.py`, `heatmap_generator.py`,
  `csrnet_detector.py` (dense crowd, optional/degraded).
- `utils/database.py` — `DatabaseManager`, the single persistence API used by Streamlit **and**
  FastAPI. SQLAlchemy-backed (see `db/`); **preserve its public method signatures and dict return
  shapes** — tests and Streamlit depend on them. Existing SQLite data must never be reset/deleted.
- `db/models.py`, `db/session.py` — SQLAlchemy declarative models + engine/session factory;
  `migrations/` (Alembic) is the schema source of truth. `DATABASE_URL` env selects backend;
  default SQLite `data/festivalguard.db`. No SQLite-specific SQL in new code.
- `frontend/` — React 18 + Vite + MUI 6. Pages in `src/pages/`, API client `src/api/client.js`
  (baseURL `/api`, JWT interceptor). Navy sidebar design system in `src/App.jsx`/`theme.js`.
- `app.py` + `dashboard/` — **legacy Streamlit, FROZEN.** Do not enhance; keep imports working.
- `datasets/`, `models/`, `sample_videos/`, `outputs/` — user data. Never overwrite weights or
  delete datasets. `notebooks/` holds the CSRNet training source that `detection/csrnet_detector.py` mirrors.

## Conventions & constraints

- Python 3.10 `.venv` (`.\\.venv\\Scripts\\python.exe`), Node LTS, Windows PowerShell.
- CPU-first, ~8 GB RAM: default imgsz 416, frame/pose intervals configurable, bounded work —
  never run all models on every frame; never block FastAPI handlers with CV inference
  (inference lives in `VideoProcessor` worker thread / `process_single_frame`).
- **Never fabricate** detections, metrics, alerts, or test results. Missing model/GT ⇒ report
  unavailable / not evaluated. Heuristic scores ≠ calibrated probabilities; label `people/m²`
  as estimated from configured area unless physically calibrated.
- No facial recognition, no identity tracking; track IDs anonymous & transient.
- Alerts are *potential* events requiring human confirmation; never auto-actuate gates/sirens/dispatch.
- Secrets only via env (`.env`); never commit `.env`; never log RTSP credentials or tokens.
- No commits/pushes/deploys/dataset downloads/long training without explicit user approval.
- Destructive ops (DB reset, deleting data/weights, `git reset --hard`) are forbidden.

## Commands

```powershell
.\.venv\Scripts\python.exe -m pytest tests/ -q
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000
cd frontend; npm run build   # production; dev: npm run dev (Vite :5173 proxies /api)
.\.venv\Scripts\python.exe scripts/verify_project.py   # full local verification (M9)
```

## Decisions log

- 2026-12-09 Option B DB: SQLAlchemy SQLite+PostgreSQL portable, Alembic baseline, preserve data.
- 2026-12-09 Demo-first M0–M6, then M7–M9. Streamlit frozen.
