"""JWT authentication, session expiration, and RBAC dependencies for FastAPI."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Any, Callable, Dict, Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from utils.auth import ROLE_PERMISSIONS, has_permission

_FALLBACK_JWT_SECRET = secrets.token_urlsafe(32)
bearer_scheme = HTTPBearer(auto_error=False)


def _get_jwt_secret() -> str:
    env_secret = os.getenv("FESTIVALGUARD_JWT_SECRET", "").strip()
    return env_secret if env_secret else _FALLBACK_JWT_SECRET


def get_jwt_expire_minutes() -> int:
    raw = os.getenv("FESTIVALGUARD_JWT_EXPIRE_MINUTES", "60").strip()
    try:
        return max(5, int(raw))
    except ValueError:
        return 60


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * ((4 - len(data) % 4) % 4)
    return base64.urlsafe_b64decode(data + padding)


def create_access_token(
    username: str,
    role: str,
    expires_minutes: Optional[int] = None,
) -> str:
    """Create a signed HS256 JWT token with subject, role, issued-at, and expiry."""
    now = int(time.time())
    exp_mins = expires_minutes if expires_minutes is not None else get_jwt_expire_minutes()
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": username,
        "role": role,
        "iat": now,
        "exp": now + int(exp_mins) * 60,
    }
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig = hmac.new(
        _get_jwt_secret().encode("utf-8"), signing_input, hashlib.sha256
    ).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}"


def decode_access_token(token: str) -> Dict[str, Any]:
    """Verify HS256 JWT signature and expiration, returning claims."""
    try:
        parts = token.split(".")
        if len(parts) != 3:
            raise ValueError("Invalid token structure")
        header_b64, payload_b64, sig_b64 = parts
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = hmac.new(
            _get_jwt_secret().encode("utf-8"), signing_input, hashlib.sha256
        ).digest()
        actual_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, actual_sig):
            raise ValueError("Invalid token signature")
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            raise ValueError("Token expired")
        if not payload.get("sub") or not payload.get("role"):
            raise ValueError("Missing subject or role")
        return payload
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or expired authentication token: {exc}",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> Dict[str, Any]:
    """FastAPI dependency extracting authenticated user claims from Bearer JWT."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    claims = decode_access_token(credentials.credentials)
    role = str(claims["role"])
    return {
        "username": str(claims["sub"]),
        "role": role,
        "permissions": ROLE_PERMISSIONS.get(role, {}),
        "exp": claims["exp"],
    }


def require_permission(permission: str) -> Callable[[Dict[str, Any]], Dict[str, Any]]:
    """Dependency factory enforcing RBAC permission checks."""

    def _checker(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
        if not has_permission(user["role"], permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user['role']}' lacks '{permission}' permission.",
            )
        return user

    return _checker
