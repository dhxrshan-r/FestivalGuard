# Session Handoff (2026-12-09, Build session)

Read first: `AGENTS.md`, `docs/implementation_tracker.md`, `docs/project_audit.md`.

## State
M0–M7 implemented and test-verified; M8/M9 implemented with honest limitations
(see `docs/final_completion_report.md` for the full evidence table). SQLite data
preserved (pre-migration backup: `data/festivalguard_pre_m1_backup.db`).
Existing DB at audit: 72 incidents / 1052 metrics / 3 users / 63 audit rows.

## Last completed (verified by execution)
- Baseline + new tests: `pytest` green (see tracker for counts at last run).
- Alembic baseline applied to the live SQLite DB; SQLAlchemy `DatabaseManager`
  preserves the old API; `DATABASE_URL` supported (PostgreSQL live server NOT
  available locally — `psql` absent — so PG is modelled/migration-tested only).
- Auth: Argon2id (+legacy bcrypt), lockout, refresh rotation/reuse detection,
  logout revocation, password change, settings validation.
- Cameras registry + test-connection; polygon zones; counter-flow + bottleneck;
  CSRNet runtime (load-verified, MAE 320.85/32 samples → experimental, off by default).
- Frontend: navy sidebar, permission nav, Cameras/Datasets/Models/Audit pages,
  polygon editor, incident In Progress/Dismiss. `npm run build` passes.
- Scripts: setup/start_*/verify_project(.ps1+.py), create_admin, validate_*,
  extract_frames, create_dataset_splits, evaluate_models, run_demo.

## Blockers / next priorities
1. Install/provide PostgreSQL → `.\scripts\verify_project.ps1 -RequirePostgres`.
2. Retrain CSRNet on GPU (notebook) → re-evaluate → only then enable by default.
3. Annotate demo/scenario clips (human) → event-level precision/recall in evaluation.
4. RTSP/IP camera + phone-shot night/rain footage for field verification.
5. Multi-stream simultaneous inference (needs GPU/more RAM; currently single engine).
   Entry/exit counts are track appearance/disappearance events (occlusion can inflate exits).

## Resume commands
```powershell
.\.venv\Scripts\python.exe -m pytest tests/ -q
.\.venv\Scripts\python.exe -m alembic upgrade head
.\scripts\verify_project.ps1 -BuildFrontend
.\scripts\start_system.ps1
```
No commits/pushes were made in this session (working tree dirty by design — review `git status` before committing; `.env`, DBs, weights, datasets, outputs are git-ignored).
