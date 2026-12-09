# Authentication Architecture

```mermaid
sequenceDiagram
    participant U as Client
    participant A as FastAPI
    participant DB as Database (SQLAlchemy)
    U->>A: POST /auth/login
    A->>DB: user + lockout state
    alt locked (5 fails / 15 min)
        A-->>U: 423 Retry-After
    else valid credentials
        A->>DB: Argon2id verify (bcrypt legacy upgrade), reset failures, audit LOGIN
        A-->>U: access JWT (HS256, jti, exp) + refresh token (hash stored)
    end
    U->>A: POST /auth/refresh
    A->>DB: rotate: revoke old (replaced_by), store new hash
    Note over A,DB: reuse of a revoked token revokes the whole family + audit
    U->>A: POST /auth/logout / change-password
    A->>DB: revoke jti (process-local) + refresh tokens, audit
```

- Passwords: Argon2id (`argon2-cffi`); pre-migration bcrypt hashes still verify
  and are transparently upgraded on next successful login.
- Access tokens: hand-rolled HS256 JWT (`api/security.py`) with `sub/role/iat/exp/jti`.
  Secret from `FESTIVALGUARD_JWT_SECRET`; placeholder values are ignored (ephemeral
  per-process fallback, tokens die on restart). Expiry `FESTIVALGUARD_JWT_EXPIRE_MINUTES` (default 60).
- Sessions: refresh rotation in DB (`refresh_tokens`, SHA-256 hashes only,
  `FESTIVALGUARD_REFRESH_EXPIRE_DAYS` default 7). Access-token revocation is
  process-local (documented limitation for multi-worker production: use a
  shared revocation store or short access TTLs).
- Throttling: 5 consecutive failures (DB-persisted counters) ⇒ 15 min lockout,
  423 responses, `LOGIN_FAILED`/`LOGIN_LOCKED_OUT` audit rows. Counter resets on success.
- Bootstrap: `/api/auth/bootstrap-admin` works only while zero users exist;
  afterwards Admins manage users (`manage_users`). CLI alternative:
  `scripts/create_admin.py` (interactive, hidden prompt, no hardcoded creds).
- RBAC (`utils/auth.py:ROLE_PERMISSIONS`): Admin (all), Control Room Operator
  (monitor/incidents/reports; no user/settings/camera management), Field Volunteer
  (assigned incidents only). Enforced server-side on every route.
