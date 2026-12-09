"""Authentication helpers: Argon2id hashing (legacy bcrypt verifies), RBAC, throttling.

New passwords are hashed with Argon2id. Existing bcrypt hashes from the
pre-migration database continue to verify so no account is locked out.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta
from typing import Dict, List, Optional

import bcrypt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from utils.database import DatabaseManager

logger = logging.getLogger(__name__)

ROLES = ["Admin", "Control Room Operator", "Field Volunteer"]

ROLE_PERMISSIONS: Dict[str, Dict[str, bool]] = {
    "Admin": {
        "configure_settings": True,
        "manage_users": True,
        "monitor_video": True,
        "view_all_incidents": True,
        "view_audit_logs": True,
        "view_cameras": True,
        "manage_cameras": True,
        "acknowledge_incident": True,
        "assign_incident": True,
        "resolve_incident": True,
        "export_reports": True,
        "send_notifications": True,
    },
    "Control Room Operator": {
        "configure_settings": False,
        "manage_users": False,
        "monitor_video": True,
        "view_all_incidents": True,
        "view_audit_logs": False,
        "view_cameras": True,
        "manage_cameras": False,
        "acknowledge_incident": True,
        "assign_incident": True,
        "resolve_incident": True,
        "export_reports": True,
        "send_notifications": True,
    },
    "Field Volunteer": {
        "configure_settings": False,
        "manage_users": False,
        "monitor_video": False,
        "view_all_incidents": False,
        "view_audit_logs": False,
        "view_cameras": False,
        "manage_cameras": False,
        "acknowledge_incident": True,
        "assign_incident": False,
        "resolve_incident": True,
        "export_reports": False,
        "send_notifications": False,
    },
}

_password_hasher = PasswordHasher()

# Login throttling policy (configurable engineering defaults).
MAX_FAILED_LOGINS = 5
LOCKOUT_MINUTES = 15
_WEAK_PASSWORDS = {"admin", "operator", "volunteer", "password", "changeme", "change-me"}


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password with Argon2id."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify against Argon2id or legacy bcrypt hashes."""
    try:
        if password_hash.startswith("$argon2"):
            try:
                return _password_hasher.verify(password_hash, plain_password)
            except VerifyMismatchError:
                return False
        if password_hash.startswith(("$2a$", "$2b$", "$2y$")):
            return bcrypt.checkpw(
                plain_password.encode("utf-8"), password_hash.encode("utf-8")
            )
        return False
    except Exception:
        return False


def needs_rehash(password_hash: str) -> bool:
    """True for legacy bcrypt hashes (transparently upgrade on next login)."""
    return password_hash.startswith(("$2a$", "$2b$", "$2y$"))


def _parse_ts(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None


def lockout_remaining_seconds(db: DatabaseManager, username: str) -> int:
    """Seconds remaining on a login lockout for username (0 = not locked)."""
    user = db.get_user(username)
    if not user:
        return 0
    locked_until = _parse_ts(user.get("locked_until"))
    if locked_until is None:
        return 0
    remaining = int((locked_until - datetime.now()).total_seconds())
    return max(0, remaining)


def record_failed_login(db: DatabaseManager, username: str) -> None:
    """Increment the consecutive-failure counter; lock at the threshold."""
    user = db.get_user(username)
    if not user:
        return
    count = int(user.get("failed_login_count") or 0) + 1
    locked_until = None
    if count >= MAX_FAILED_LOGINS:
        locked_until = (
            datetime.now() + timedelta(minutes=LOCKOUT_MINUTES)
        ).strftime("%Y-%m-%d %H:%M:%S")
    db.update_user_security(
        username, failed_login_count=count, locked_until=locked_until or ""
    )


def record_successful_login(db: DatabaseManager, username: str) -> None:
    db.update_user_security(
        username,
        failed_login_count=0,
        locked_until="",
        last_login_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    )


def seed_users_from_env(db: DatabaseManager) -> List[str]:
    """Seed initial users from environment variables if configured and missing."""
    created: List[str] = []
    candidates = [
        (
            os.getenv("FESTIVALGUARD_ADMIN_USER", ""),
            os.getenv("FESTIVALGUARD_ADMIN_PASSWORD", ""),
            "Admin",
        ),
        (
            os.getenv("FESTIVALGUARD_OPERATOR_USER", ""),
            os.getenv("FESTIVALGUARD_OPERATOR_PASSWORD", ""),
            "Control Room Operator",
        ),
        (
            os.getenv("FESTIVALGUARD_VOLUNTEER_USER", ""),
            os.getenv("FESTIVALGUARD_VOLUNTEER_PASSWORD", ""),
            "Field Volunteer",
        ),
    ]
    for username, password, role in candidates:
        username = (username or "").strip()
        if username and password and db.get_user(username) is None:
            if password == username or password.lower() in _WEAK_PASSWORDS or len(password) < 8:
                logger.warning(
                    "Refusing to seed user %s (%s): password is weak/default. "
                    "Set a strong >=8-char password or use scripts/create_admin.py.",
                    username,
                    role,
                )
                continue
            if db.create_user(username, hash_password(password), role):
                created.append(username)
    return created


def authenticate_user(
    db: DatabaseManager, username: str, password: str
) -> Optional[Dict[str, str]]:
    """Validate credentials, honoring lockout and upgrading legacy hashes."""
    if lockout_remaining_seconds(db, username) > 0:
        return None
    user = db.get_user(username)
    if not user:
        return None
    if verify_password(password, user["password_hash"]):
        if needs_rehash(user["password_hash"]):
            db.update_user_security(username, password_hash=hash_password(password))
        return {"username": user["username"], "role": user["role"]}
    return None


def has_permission(role: str, permission: str) -> bool:
    """Check whether a role has a specific permission."""
    return ROLE_PERMISSIONS.get(role, {}).get(permission, False)
