# Implementation Tracker

Statuses: NOT STARTED · IN PROGRESS · IMPLEMENTED · VERIFIED · FAILED · BLOCKED.
"Verified" requires executed tests/builds in this repo — never documentation claims.

## Decisions (user-approved 2026-12-09)

1. **Database Option B:** SQLAlchemy models portable SQLite↔PostgreSQL, Alembic from
   day one, `DATABASE_URL` config, SQLite for local dev, preserve existing records,
   PostgreSQL integration verified before final release (server not installed locally → BLOCKED for live PG, models/migrations must be PG-compatible and tested by URL/engine construction).
2. **Scope:** Demo-first M0–M6 (end-to-end functional app), then M7–M9.
3. **Legacy Streamlit frozen** as-is; React+FastAPI is primary; reuse AI modules.

## Milestones

| Milestone | Scope | Status | Evidence |
|---|---|---|---|
| M0 Audit | Baseline pytest (21 passed), inventory, this tracker, `project_audit.md`, `AGENTS.md`, `SESSION_HANDOFF.md` | VERIFIED | pytest 2026-12-09 |
| M1 Foundation/DB | SQLAlchemy models + Alembic + `DATABASE_URL`, `DatabaseManager` rewritten preserving API & data, settings validation | VERIFIED (SQLite); live PostgreSQL BLOCKED (no server locally) | alembic upgrade head ok; counts preserved 72/1052/3/63; `tests/test_m_features.py` DB tests |
| M2 Auth/RBAC | Argon2id (+bcrypt verify), throttling, logout revocation (`jti`), refresh rotation, password change, remove default creds | VERIFIED | auth tests in `test_m_features.py`; verifier shows weak-seed refusal |
| M3 Cameras & zones | Camera registry API + health/test-connection; polygon zones backend+frontend | VERIFIED | camera API test (sample clip Online after verified frame); polygon unit tests; VenueMap editor builds |
| M4 AI modules | Counter-flow, bottleneck, CSRNet runtime (verified load), fall state labels, track entry/exit metrics | VERIFIED (logic); CSRNet accuracy FAILED-quality checkpoint (documented, disabled by default) | motion tests; CSRNet load/inference tests; evaluation MAE 320.85 |
| M5 Risk/alerts/incidents | New alert types, incident statuses, WS present | VERIFIED | alert-engine + lifecycle API tests; demo run emitted 4 incidents in isolated DB |
| M6 Frontend | Navy sidebar, permission nav, Cameras/Datasets/Models/Audit pages, live monitoring/camera controls | VERIFIED (build) | `npm run build` succeeds; no frontend unit tests (gap noted) |
| M7 Analytics/reports/data | Analytics summary/events APIs, dataset/model registry APIs, manifests | VERIFIED | API tests; validators wrote manifests (716 pairs ok) |
| M8 Eval/security/perf | Measured CSRNet MAE/RMSE, pipeline latency, pipeline 118–191 ms/frame | VERIFIED (measured, limitations documented) | `outputs/evaluation/evaluation_20261209_185434.json`; `docs/model_evaluation.md` |
| M9 Deploy/docs/GitHub | Scripts + docs set + final report; `.gitignore` already excludes secrets/weights/data | VERIFIED locally; no commit/push/deploy (approval-bound) | `scripts/verify_project.py` exit 0; `docs/final_completion_report.md` |

## Requirement traceability (PDF → implementation)

| PDF requirement | Implementation | Verification | Status |
|---|---|---|---|
| Auth & roles (JWT, timeouts, audit) | `api/security.py`, `utils/auth.py`, `api/main.py` auth routes | `tests/test_api.py` | IMPLEMENTED (hardening in M2) |
| Cameras & zones | `VideoProcessor`, `ZoneManager`, camera registry (M3) | worker + zone tests | PARTIAL → M3 |
| Overcrowding (YOLO/CSRNet, levels, trend) | `CrowdDetector`, `ZoneManager.classify_density`, CSRNet (M4) | zone/risk tests; CSRNet eval M8 | PARTIAL → M4/M8 |
| Blocked pathway (segment, time-based) | `PathwayDetector`, `AlertEngine` | risk tests | IMPLEMENTED (polygon M3) |
| Fall + lying (pose) | `FallDetector.evaluate_pose_cues` + persistence | risk tests | IMPLEMENTED |
| Sudden movement/surge/counter-flow/bottleneck | `MotionDetector` (surge); counter-flow/bottleneck M4 | risk tests; M4 tests TBD | PARTIAL → M4 |
| Alerts & incidents | `AlertEngine`, `NotificationDispatcher`, incident routes | alert/notifier/API tests | IMPLEMENTED (statuses M5) |
| Dashboard/reports/admin | React pages, ReportLab PDF/CSV, health endpoint | DB/report tests; frontend build M6 | PARTIAL → M6/M7 |
| Perf <3s (target) | Frame skip, intervals, 416px default | measured M8 (not guaranteed on CPU) | NOT STARTED |
| Privacy/no identification | Anonymous track IDs, no face recognition anywhere | code inspection | IMPLEMENTED |

## Blockers

- PostgreSQL server not installed (`psql` absent) → live-PG verification BLOCKED until user installs it or approves a container; SQLite + PG-compatible Alembic must merge cleanly meanwhile.
- No RTSP/IP camera or drone hardware available → live-source paths verified by code + invalid-source handling only; recorded-video and webcam-index paths are testable.
- No ground-truth event annotations for the sample clip → event-level precision/recall reported as *not evaluated* (M8); CSRNet MAE/RMSE measurable against ShanghaiTech `.mat` density maps.
- External notification credentials (SMTP/Twilio) absent → in-app alerts functional; channel readiness already reported by API.

## Session log

- 2026-12-09 M0: baseline pytest 21 passed; inventory (DB 72 incidents/1052 metrics/3 users/63 audit; 716 dataset pairs; 4 model files; 1 sample video 96f@12fps). Installed alembic/argon2-cffi/psycopg/ruff into `.venv`.
- 2026-12-09 M1–M9 executed: SQLAlchemy+Alembic (data preserved, backup `data/festivalguard_pre_m1_backup.db`), auth hardening, cameras, polygon zones, counter-flow/bottleneck/CSRNet modules, incident lifecycle, frontend pages/nav, analytics/registries, evaluation (CSRNet MAE 320.85 n=32; pipeline 118 ms pose-off / 191 ms pose-on), scripts + docs. Final: **36 passed**, ruff F/E9 clean, `npm run build` ok, `verify_project.py` exit 0, demo runner processed 96 frames with real incidents in isolated DB. Status: **FUNCTIONAL MVP** (see final report for blockers: live PostgreSQL, CSRNet retraining, event GT annotations, multi-stream inference, frontend tests).
