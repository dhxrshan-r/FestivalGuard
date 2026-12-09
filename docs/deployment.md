# Deployment (local-first; production-ready path documented, not yet live-verified)

## Local development (verified path)
```powershell
.\scripts\setup.ps1            # venv + pip + npm + .env + alembic upgrade head
.\scripts\start_system.ps1     # migrate, build frontend, backend on :8000, health-check
.\.venv\Scripts\python.exe scripts\create_admin.py   # first Admin (interactive)
.\scripts\verify_project.ps1   # full verification; -BuildFrontend / -RequirePostgres flags
```
Dev with HMR: `start_backend.ps1` + `start_frontend.ps1` (Vite :5173 → API :8000).

## Production requirements (before public exposure)
1. PostgreSQL: set `DATABASE_URL=postgresql+psycopg://…`, run `alembic upgrade head`
   (same migrations; PG live-verification is still pending a server — see tracker).
2. Strong `FESTIVALGUARD_JWT_SECRET`; HTTPS behind a reverse proxy (NGINX/Caddy)
   terminating TLS; Secure/HttpOnly cookie strategy if cookies are introduced.
3. Secrets via environment/secret manager only; camera RTSP credentials vaulted,
   never committed. Restrict CORS to the deployed origin.
4. Backups: nightly `pg_dump` + `outputs/` snapshot archive; test restore.
5. Monitoring: `/healthz` liveness + `/api/health` (auth) for readiness probes;
   log shipping for backend/audit; alert on disk growth from snapshots/metrics.
6. Existing Docker assets (`Dockerfile`, `docker-compose.yml`, `render.yaml`,
   HF Spaces config in README header) remain from the MVP era — re-validate them
   against current `requirements.txt` before any cloud deploy; do not deploy to a
   public server without explicit approval. GPU hosts: set `FESTIVALGUARD_DEVICE=cuda`.

Database backup (SQLite dev): copy `data/festivalguard.db` (+ `-wal`/`-shm`)
while the app is stopped, or use `alembic`/SQLAlchemy export; migrations are
additive so upgrades never need a reset.
