# Security & Privacy Design

Verified controls (with file pointers):
- Passwords: Argon2id (`utils/auth.py`), legacy bcrypt verifies + upgrades. No default credentials ship (`.env.example` blanks; seeder refuses weak/default-equal passwords).
- JWT HS256 with `jti`, expiry, process-local revocation on logout/password-change; rotating refresh tokens hashed (SHA-256) in DB with reuse detection (`api/security.py`, `api/main.py` auth routes).
- Login throttling: 5 failures ⇒ 15 min DB-persisted lockout, 423 + audit (`utils/auth.py`).
- RBAC enforced server-side on every route (`require_permission`); frontend nav hiding is cosmetic. Volunteers scoped to assigned incidents in SQL.
- CORS: explicit localhost origins + `FESTIVALGUARD_CORS_ORIGINS`; credentials allowed only for those origins.
- Uploads: extension allow-list, temp files, previous upload cleanup; sample paths resolved inside `sample_videos/` (traversal rejected); RTSP scheme allow-list; camera credentials masked in API responses/logs (`_mask_source_ref`).
- SQL: SQLAlchemy parameterized queries only (no string-built SQL).
- Secrets: env-only (`.env` git-ignored and verified untracked by `scripts/verify_project.py`); SMTP/Twilio secrets never stored in DB; notification logs record channel/recipient/status only.
- Audit trail: login/logout/refresh/password/user/camera/settings/incident actions (`audit_logs`, Admin-only read).

Privacy/ethics: **no facial recognition, no identification/profiling** — anonymous
transient track IDs + skeletons only; snapshots are incident evidence under
`outputs/snapshots/` (no public URLs; served behind auth). Evidence retention is
operator-managed (delete files/rows per venue policy; no auto-purge implemented —
documented limitation). The system is an operator-assistance prototype, **not** a
certified emergency system: false positives/negatives occur (see
`model_evaluation.md`), camera-motion can mimic crowd surge, and all consequential
decisions require human confirmation.

Production gaps before internet exposure: HTTPS + secure cookies/reverse proxy,
multi-worker shared token-revocation store, encrypted DB/backups, credential
vaulting for cameras, rate limiting/WAF, and a tested restore drill.
