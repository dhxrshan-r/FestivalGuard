"""Lightweight local session-based authentication and role-based permissions.

Note: This MVP implements local session-based authentication with bcrypt-hashed
passwords stored in SQLite. It is NOT production-grade JWT or OAuth2 security.
"""

from __future__ import annotations

import os
from typing import Dict, List, Optional

import bcrypt

from utils.database import DatabaseManager

ROLES = ["Admin", "Control Room Operator", "Field Volunteer"]

ROLE_PERMISSIONS: Dict[str, Dict[str, bool]] = {
    "Admin": {
        "configure_settings": True,
        "manage_users": True,
        "monitor_video": True,
        "view_all_incidents": True,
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
        "acknowledge_incident": True,
        "assign_incident": False,
        "resolve_incident": True,
        "export_reports": False,
        "send_notifications": False,
    },
}


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(plain_password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"), password_hash.encode("utf-8")
        )
    except Exception:
        return False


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
        if username and password and db.get_user(username) is None:
            if db.create_user(username, hash_password(password), role):
                created.append(username)
    return created


def authenticate_user(
    db: DatabaseManager, username: str, password: str
) -> Optional[Dict[str, str]]:
    """Validate credentials against SQLite user table."""
    user = db.get_user(username)
    if not user:
        return None
    if verify_password(password, user["password_hash"]):
        return {"username": user["username"], "role": user["role"]}
    return None


def has_permission(role: str, permission: str) -> bool:
    """Check whether a role has a specific permission."""
    return ROLE_PERMISSIONS.get(role, {}).get(permission, False)
