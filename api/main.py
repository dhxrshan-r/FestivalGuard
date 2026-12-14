"""FastAPI production backend wrapping core/ and detection/ services."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Any, AsyncGenerator, Dict, List, Optional, Tuple

import cv2
from fastapi import (
    Depends,
    FastAPI,
    File,
    HTTPException,
    Query,
    Response,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
import psutil

from api.schemas import (
    AssignIncidentRequest,
    BootstrapAdminRequest,
    CameraPayload,
    CameraUpdatePayload,
    ChangePasswordRequest,
    CreateUserRequest,
    DismissIncidentRequest,
    IncidentStatusRequest,
    LoginRequest,
    LogoutRequest,
    PlaybackOptionsRequest,
    RefreshTokenRequest,
    ResolveIncidentRequest,
    SeekRequest,
    StartMonitoringRequest,
    ZonePayload,
)
from api.security import (
    create_access_token,
    decode_access_token,
    get_current_user,
    get_jwt_expire_minutes,
    get_refresh_expire_days,
    require_permission,
    revoke_access_token_jti,
)
from config import (
    APP_NAME,
    APP_SUBTITLE,
    APP_VERSION,
    BASE_DIR,
    CLIPS_DIR,
    DEFAULT_SETTINGS,
    EVENT_NAME_DEFAULT,
    OUTPUTS_DIR,
    SAMPLE_VIDEOS_DIR,
    SNAPSHOTS_DIR,
    SUPPORTED_VIDEO_EXTENSIONS,
)
from core.model_manager import ModelManager
from detection.stream_pool import StreamPool
from detection.video_processor import VideoProcessor
from utils.auth import (
    ROLE_PERMISSIONS,
    ROLES,
    authenticate_user,
    hash_password,
    has_permission,
    lockout_remaining_seconds,
    record_failed_login,
    record_successful_login,
    seed_users_from_env,
    verify_password,
)
from utils.database import DatabaseManager
from utils.report_generator import (
    generate_incidents_csv,
    generate_metrics_csv,
    generate_safety_report_pdf,
)


def _extract_ws_or_img_user(
    token: Optional[str],
    auth_header: Optional[str] = None,
) -> Dict[str, Any]:
    raw_token = token
    if not raw_token and auth_header and auth_header.lower().startswith("bearer "):
        raw_token = auth_header.split(" ", 1)[1].strip()
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication token",
        )
    claims = decode_access_token(raw_token)
    role = str(claims["role"])
    return {
        "username": str(claims["sub"]),
        "role": role,
        "permissions": ROLE_PERMISSIONS.get(role, {}),
    }


def _hash_refresh_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _issue_tokens(db_mgr: "DatabaseManager", username: str, role: str) -> Dict[str, Any]:
    """Create access token + rotating refresh token (only its hash is stored)."""
    import secrets as _secrets
    from datetime import datetime as _dt, timedelta as _td

    access_token = create_access_token(username, role)
    raw_refresh = _secrets.token_urlsafe(48)
    expires_at = (_dt.now() + _td(days=get_refresh_expire_days())).strftime(
        "%Y-%m-%d %H:%M:%S"
    )
    db_mgr.store_refresh_token(username, _hash_refresh_token(raw_refresh), expires_at)
    return {
        "access_token": access_token,
        "refresh_token": raw_refresh,
        "token_type": "bearer",
        "expires_in_minutes": get_jwt_expire_minutes(),
        "refresh_expires_in_days": get_refresh_expire_days(),
        "user": {
            "username": username,
            "role": role,
            "permissions": ROLE_PERMISSIONS.get(role, {}),
        },
    }


def _mask_source_ref(source_ref: Optional[str]) -> Optional[str]:
    """Mask credentials in a stored camera source URL for API responses."""
    if not source_ref:
        return source_ref
    if "://" in source_ref and "@" in source_ref:
        scheme, rest = source_ref.split("://", 1)
        return f"{scheme}://***@{rest.split('@', 1)[1]}"
    return source_ref


def _camera_public(cam: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(cam)
    out["source_ref_masked"] = _mask_source_ref(out.get("source_ref"))
    out.pop("source_ref", None)
    return out


def _validate_settings_updates(updates: Dict[str, Any]) -> None:
    """Reject unknown keys and out-of-range values (backend validation, M1)."""
    allowed = set(DEFAULT_SETTINGS.keys())
    unknown = sorted(set(updates.keys()) - allowed)
    if unknown:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown setting(s): {unknown}. Allowed: {sorted(allowed)}",
        )
    numeric_ranges = {
        "confidence_threshold": (0.05, 0.95),
        "frame_interval": (1, 20),
        "pose_interval": (1, 20),
        "heatmap_alpha": (0.0, 1.0),
        "density_low_max": (0.01, 20.0),
        "density_moderate_max": (0.01, 20.0),
        "density_high_max": (0.01, 20.0),
        "overcrowding_persistence_sec": (0.0, 3600.0),
        "pathway_occupancy_threshold": (1, 10000),
        "pathway_overlap_threshold": (0.0, 1.0),
        "pathway_blockage_duration_sec": (0.0, 3600.0),
        "fall_persistence_sec": (0.0, 3600.0),
        "fall_keypoint_conf": (0.0, 1.0),
        "motion_sensitivity": (1.0, 20.0),
        "motion_persistence_sec": (0.0, 3600.0),
        "motion_high_pixel_ratio_threshold": (0.0, 1.0),
        "alert_cooldown_sec": (1.0, 86400.0),
        "max_history_points": (10, 100000),
        "counterflow_persistence_sec": (0.0, 3600.0),
        "counterflow_min_intensity": (0.0, 50.0),
        "bottleneck_duration_sec": (0.0, 3600.0),
        "bottleneck_min_people": (1, 100000),
        "counterflow_angle_tolerance_deg": (10.0, 180.0),
        "enable_csrnet_interval": (1, 1000),
    }
    for key, (lo, hi) in numeric_ranges.items():
        if key in updates:
            val = updates[key]
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                raise HTTPException(status_code=400, detail=f"{key} must be a number.")
            if not (lo <= float(val) <= hi):
                raise HTTPException(
                    status_code=400, detail=f"{key} must be between {lo} and {hi}."
                )
    if "inference_size" in updates and int(updates["inference_size"]) not in (
        320,
        416,
        640,
        960,
    ):
        raise HTTPException(
            status_code=400, detail="inference_size must be one of 320, 416, 640, 960."
        )
    bool_keys = {
        "use_tracking", "enable_crowd", "enable_fall", "enable_pathway",
        "enable_motion", "enable_heatmap", "enable_csrnet", "enable_csrnet_overlay", "audible_alerts",
        "notifications_enabled", "notify_email_enabled", "notify_webhook_enabled",
        "notify_twilio_sms_enabled", "notify_twilio_whatsapp_enabled",
        "smtp_use_tls",
    }
    for key in bool_keys:
        if key in updates and not isinstance(updates[key], bool):
            raise HTTPException(status_code=400, detail=f"{key} must be a boolean.")
    merged_probe = {**DEFAULT_SETTINGS, **updates}
    if not (
        float(merged_probe["density_low_max"])
        < float(merged_probe["density_moderate_max"])
        < float(merged_probe["density_high_max"])
    ):
        raise HTTPException(
            status_code=400,
            detail="Density thresholds must satisfy low < moderate < high.",
        )


_TRANSCODE_LOCK = threading.Lock()
_MEDIA_TYPE_MAP = {
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".avi": "video/x-msvideo",
    ".mkv": "video/x-matroska",
    ".webm": "video/webm",
}
_MP4_BROWSER_CODECS = {"avc1", "h264", "x264", "av01"}
_WEBM_BROWSER_CODECS = {"vp80", "vp90", "av01"}


def _read_video_fourcc(src_path: Path) -> str:
    cap = cv2.VideoCapture(str(src_path))
    if not cap.isOpened():
        cap.release()
        return ""
    try:
        raw = int(cap.get(cv2.CAP_PROP_FOURCC)) & 0xFFFFFFFF
        return raw.to_bytes(4, "little").decode("ascii", errors="ignore").strip().lower()
    finally:
        cap.release()


def _get_browser_playable_video(src_path: Path) -> Tuple[Path, str]:
    """Return a browser-playable video path (H.264 MP4 or VP8 WebM), transcoding if needed."""
    ext = src_path.suffix.lower()
    fourcc = _read_video_fourcc(src_path)
    if ext in {".mp4", ".mov"} and fourcc in _MP4_BROWSER_CODECS:
        return src_path, _MEDIA_TYPE_MAP.get(ext, "video/mp4")
    if ext == ".webm" and fourcc in _WEBM_BROWSER_CODECS:
        return src_path, "video/webm"

    cache_dir = OUTPUTS_DIR / "video_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    stat = src_path.stat()
    key = hashlib.sha1(
        f"{src_path.resolve()}|{stat.st_size}|{stat.st_mtime_ns}".encode("utf-8")
    ).hexdigest()[:16]
    cached_mp4 = cache_dir / f"{src_path.stem}_{key}.mp4"
    cached_webm = cache_dir / f"{src_path.stem}_{key}.webm"

    if cached_mp4.exists() and cached_mp4.stat().st_size > 0:
        return cached_mp4, "video/mp4"
    if cached_webm.exists() and cached_webm.stat().st_size > 0:
        return cached_webm, "video/webm"

    with _TRANSCODE_LOCK:
        if cached_mp4.exists() and cached_mp4.stat().st_size > 0:
            return cached_mp4, "video/mp4"
        if cached_webm.exists() and cached_webm.stat().st_size > 0:
            return cached_webm, "video/webm"

        cap = cv2.VideoCapture(str(src_path))
        if not cap.isOpened():
            cap.release()
            return src_path, _MEDIA_TYPE_MAP.get(ext, "video/mp4")

        fps = cap.get(cv2.CAP_PROP_FPS) or 15.0
        if fps <= 0 or fps > 120:
            fps = 15.0
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if width <= 0 or height <= 0:
            cap.release()
            return src_path, _MEDIA_TYPE_MAP.get(ext, "video/mp4")

        candidates = [
            (cv2.CAP_MSMF, "H264", cached_mp4, "video/mp4"),
            (cv2.CAP_ANY, "avc1", cached_mp4, "video/mp4"),
            (cv2.CAP_FFMPEG, "VP80", cached_webm, "video/webm"),
        ]
        # Prefer system ffmpeg when installed (supports H.264 +faststart in Linux containers)
        ffmpeg_bin = shutil.which("ffmpeg")
        if ffmpeg_bin:
            cap.release()
            tmp_ff = cached_mp4.with_name(f".tmp_{cached_mp4.name}")
            try:
                proc_ff = subprocess.run(
                    [
                        ffmpeg_bin,
                        "-y",
                        "-i",
                        str(src_path),
                        "-c:v",
                        "libx264",
                        "-preset",
                        "veryfast",
                        "-pix_fmt",
                        "yuv420p",
                        "-movflags",
                        "+faststart",
                        "-c:a",
                        "aac",
                        str(tmp_ff),
                    ],
                    capture_output=True,
                    timeout=120,
                    check=False,
                )
                if proc_ff.returncode == 0 and tmp_ff.exists() and tmp_ff.stat().st_size > 0:
                    os.replace(tmp_ff, cached_mp4)
                    return cached_mp4, "video/mp4"
            except Exception:
                pass
            tmp_ff.unlink(missing_ok=True)
            cap = cv2.VideoCapture(str(src_path))
            if not cap.isOpened():
                cap.release()
                return src_path, _MEDIA_TYPE_MAP.get(ext, "video/mp4")

        for backend, codec, target_path, mime in candidates:
            tmp_path = target_path.with_name(f".tmp_{target_path.name}")
            writer = cv2.VideoWriter(
                str(tmp_path),
                backend,
                cv2.VideoWriter_fourcc(*codec),
                float(fps),
                (width, height),
            )
            if not writer.isOpened():
                writer.release()
                if tmp_path.exists():
                    tmp_path.unlink(missing_ok=True)
                continue

            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            written = 0
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                writer.write(frame)
                written += 1
            writer.release()

            if written > 0 and tmp_path.exists() and tmp_path.stat().st_size > 0:
                os.replace(tmp_path, target_path)
                cap.release()
                return target_path, mime
            tmp_path.unlink(missing_ok=True)

        cap.release()
    return src_path, _MEDIA_TYPE_MAP.get(ext, "video/mp4")


def mount_frontend_spa(app: FastAPI) -> None:
    """Mount built React SPA assets and catch-all routes onto a FastAPI app."""
    dist_dir = BASE_DIR / "frontend" / "dist"
    if not (dist_dir.exists() and (dist_dir / "index.html").exists()):
        print(f"[SPA] Skipping frontend mount; missing {dist_dir / 'index.html'}", flush=True)
        return
    print(f"[SPA] Mounting React frontend from {dist_dir}", flush=True)

    if not any(getattr(r, "name", "") == "frontend-assets" for r in app.router.routes):
        app.mount(
            "/assets",
            StaticFiles(directory=str(dist_dir / "assets")),
            name="frontend-assets",
        )

    @app.get("/", include_in_schema=False)
    def serve_spa_root() -> FileResponse:
        return FileResponse(str(dist_dir / "index.html"))

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str) -> FileResponse:
        target = dist_dir / full_path
        if full_path and target.exists() and target.is_file():
            return FileResponse(str(target))
        return FileResponse(str(dist_dir / "index.html"))


def create_app(
    db: Optional[DatabaseManager] = None,
    model_manager: Optional[ModelManager] = None,
    processor: Optional[VideoProcessor] = None,
    mount_spa: bool = True,
) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    owns_db = db is None
    db_mgr = db or DatabaseManager()
    seed_users_from_env(db_mgr)
    mm = model_manager or ModelManager()
    proc = processor or VideoProcessor(
        db=db_mgr,
        model_manager=mm,
        settings=db_mgr.load_all_settings(),
        zones=db_mgr.load_zones(),
    )
    pool = StreamPool(db=db_mgr)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
        yield
        pool.stop_all()
        proc.stop()
        proc.notifier.stop()
        if owns_db:
            db_mgr.close()

    app = FastAPI(
        title=f"{APP_NAME} API",
        description=APP_SUBTITLE,
        version=APP_VERSION,
        lifespan=lifespan,
    )

    app.state.db = db_mgr
    app.state.model_manager = mm
    app.state.processor = proc
    app.state.stream_pool = pool
    app.state.uploaded_temp_path = None

    extra_origins = [
        o.strip()
        for o in os.getenv("FESTIVALGUARD_CORS_ORIGINS", "").split(",")
        if o.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            *extra_origins,
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    SNAPSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    app.mount("/snapshots", StaticFiles(directory=str(SNAPSHOTS_DIR)), name="snapshots")
    CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    app.mount("/clips", StaticFiles(directory=str(CLIPS_DIR)), name="clips")

    @app.get("/healthz", include_in_schema=False)
    def liveness_probe() -> Dict[str, str]:
        """Lightweight unauthenticated health probe for Docker and cloud load balancers."""
        return {"status": "ok", "version": APP_VERSION}

    @app.get("/metrics", include_in_schema=False)
    def prometheus_metrics() -> Response:
        """Prometheus text-format operational metrics (no PII or secrets)."""
        snap = proc.get_snapshot()
        tel = snap.get("telemetry") or {}
        pool_info = pool.summary()
        rss_mb = psutil.Process(os.getpid()).memory_info().rss / (1024.0 * 1024.0)
        lines = [
            "# HELP festivalguard_db_healthy 1 if database connection is healthy.",
            "# TYPE festivalguard_db_healthy gauge",
            f"festivalguard_db_healthy {1 if db_mgr.is_healthy() else 0}",
            "# HELP festivalguard_stream_running 1 if primary video stream is active.",
            "# TYPE festivalguard_stream_running gauge",
            f"festivalguard_stream_running {1 if snap.get('is_running') else 0}",
            "# HELP festivalguard_people_count Latest detected person count on primary stream.",
            "# TYPE festivalguard_people_count gauge",
            f"festivalguard_people_count {int(tel.get('people_count', 0) or 0)}",
            "# HELP festivalguard_processing_fps Latest primary stream processing FPS.",
            "# TYPE festivalguard_processing_fps gauge",
            f"festivalguard_processing_fps {float(snap.get('processing_fps', 0.0) or 0.0):.2f}",
            "# HELP festivalguard_last_inference_ms Latest frame processing latency in ms.",
            "# TYPE festivalguard_last_inference_ms gauge",
            f"festivalguard_last_inference_ms {float(snap.get('last_inference_ms', 0.0) or 0.0):.2f}",
            "# HELP festivalguard_processed_frames_total Total processed frames on primary stream.",
            "# TYPE festivalguard_processed_frames_total counter",
            f"festivalguard_processed_frames_total {int(snap.get('processed_frames', 0) or 0)}",
            "# HELP festivalguard_pooled_streams_active Active concurrent pooled camera streams.",
            "# TYPE festivalguard_pooled_streams_active gauge",
            f"festivalguard_pooled_streams_active {int(pool_info.get('active_count', 0))}",
            "# HELP festivalguard_process_ram_mb Backend process resident memory in MB.",
            "# TYPE festivalguard_process_ram_mb gauge",
            f"festivalguard_process_ram_mb {rss_mb:.2f}",
        ]
        return Response(content="\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")

    # ------------------------------------------------------------------
    # Authentication & Users
    # ------------------------------------------------------------------
    @app.get("/api/auth/status")
    def auth_status() -> Dict[str, Any]:
        users = db_mgr.list_users()
        return {
            "has_users": len(users) > 0,
            "roles": ROLES,
            "app_name": APP_NAME,
            "app_version": APP_VERSION,
        }

    @app.post("/api/auth/bootstrap-admin")
    def bootstrap_admin(req: BootstrapAdminRequest) -> Dict[str, Any]:
        if db_mgr.list_users():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Users already exist. Sign in as an Admin to create more users.",
            )
        ok = db_mgr.create_user(req.username.strip(), hash_password(req.password), "Admin")
        if not ok:
            raise HTTPException(status_code=400, detail="Could not create Admin user.")
        db_mgr.insert_audit_log(
            req.username.strip(), "Admin", "BOOTSTRAP_ADMIN", req.username.strip()
        )
        return _issue_tokens(db_mgr, req.username.strip(), "Admin")

    @app.post("/api/auth/login")
    def login(req: LoginRequest) -> Dict[str, Any]:
        remaining = lockout_remaining_seconds(db_mgr, req.username)
        if remaining > 0:
            db_mgr.insert_audit_log(
                req.username.strip(), "Unknown", "LOGIN_LOCKED_OUT", req.username.strip(),
                f"retry_after_sec={remaining}",
            )
            raise HTTPException(
                status_code=423,
                detail=f"Account temporarily locked due to failed logins. Retry after {remaining}s.",
                headers={"Retry-After": str(remaining)},
            )
        user = authenticate_user(db_mgr, req.username, req.password)
        if not user:
            record_failed_login(db_mgr, req.username)
            db_mgr.insert_audit_log(
                req.username.strip(), "Unknown", "LOGIN_FAILED", req.username.strip()
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid username or password",
            )
        record_successful_login(db_mgr, user["username"])
        tokens = _issue_tokens(db_mgr, user["username"], user["role"])
        db_mgr.insert_audit_log(user["username"], user["role"], "LOGIN", user["username"])
        return tokens

    @app.post("/api/auth/refresh")
    def refresh_tokens(req: RefreshTokenRequest) -> Dict[str, Any]:
        token_hash = _hash_refresh_token(req.refresh_token)
        row = db_mgr.find_refresh_token(token_hash)
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token."
            )
        if row.get("revoked_at"):
            # Reuse of a rotated/revoked token: treat as possible theft.
            db_mgr.revoke_all_refresh_tokens(str(row["username"]))
            db_mgr.insert_audit_log(
                str(row["username"]), "Unknown", "REFRESH_REUSE_DETECTED", str(row["username"])
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Refresh token already used. Please sign in again.",
            )
        expires = row.get("expires_at") or ""
        try:
            exp_dt = datetime.strptime(expires, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            exp_dt = None
        if exp_dt is None or exp_dt < datetime.now():
            db_mgr.revoke_refresh_token(token_hash)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired."
            )
        account = db_mgr.get_user(str(row["username"]))
        if account is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Account no longer exists."
            )
        tokens = _issue_tokens(db_mgr, account["username"], account["role"])
        db_mgr.revoke_refresh_token(
            token_hash, replaced_by_hash=_hash_refresh_token(tokens["refresh_token"])
        )
        db_mgr.insert_audit_log(
            account["username"], account["role"], "TOKEN_REFRESH", account["username"]
        )
        return tokens

    @app.post("/api/auth/logout")
    def logout(
        req: LogoutRequest,
        user: Dict[str, Any] = Depends(get_current_user),
    ) -> Dict[str, Any]:
        if user.get("jti"):
            revoke_access_token_jti(str(user["jti"]))
        if req.refresh_token:
            db_mgr.revoke_refresh_token(_hash_refresh_token(req.refresh_token))
        db_mgr.insert_audit_log(user["username"], user["role"], "LOGOUT", user["username"])
        return {"logged_out": True}

    @app.post("/api/auth/change-password")
    def change_password(
        req: ChangePasswordRequest,
        user: Dict[str, Any] = Depends(get_current_user),
    ) -> Dict[str, Any]:
        account = db_mgr.get_user(user["username"])
        if account is None or not verify_password(
            req.current_password, account["password_hash"]
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Current password is incorrect."
            )
        if req.new_password == user["username"] or len(req.new_password) < 8:
            raise HTTPException(
                status_code=400,
                detail="New password must be >= 8 characters and differ from username.",
            )
        db_mgr.update_user_security(
            user["username"], password_hash=hash_password(req.new_password)
        )
        db_mgr.revoke_all_refresh_tokens(user["username"])
        if user.get("jti"):
            revoke_access_token_jti(str(user["jti"]))
        db_mgr.insert_audit_log(
            user["username"], user["role"], "PASSWORD_CHANGE", user["username"]
        )
        return {"password_changed": True, "detail": "Sign in again with the new password."}

    @app.get("/api/auth/me")
    def get_me(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
        return user

    @app.get("/api/users")
    def list_users(
        _user: Dict[str, Any] = Depends(require_permission("manage_users")),
    ) -> List[Dict[str, Any]]:
        return db_mgr.list_users()

    @app.post("/api/users", status_code=status.HTTP_201_CREATED)
    def create_user(
        req: CreateUserRequest,
        user: Dict[str, Any] = Depends(require_permission("manage_users")),
    ) -> Dict[str, Any]:
        if req.role not in ROLES:
            raise HTTPException(status_code=400, detail=f"Invalid role. Allowed: {ROLES}")
        ok = db_mgr.create_user(req.username.strip(), hash_password(req.password), req.role)
        if not ok:
            raise HTTPException(status_code=409, detail="Username already exists.")
        db_mgr.insert_audit_log(
            user["username"],
            user["role"],
            "CREATE_USER",
            req.username.strip(),
            f"role={req.role}",
        )
        return {"username": req.username.strip(), "role": req.role}

    @app.delete("/api/users/{username}")
    def delete_user(
        username: str,
        user: Dict[str, Any] = Depends(require_permission("manage_users")),
    ) -> Dict[str, Any]:
        if username == user["username"]:
            raise HTTPException(status_code=400, detail="Cannot delete the active user.")
        deleted = db_mgr.delete_user(username)
        if not deleted:
            raise HTTPException(status_code=404, detail="User not found.")
        db_mgr.insert_audit_log(user["username"], user["role"], "DELETE_USER", username)
        return {"deleted": username}

    @app.get("/api/audit-logs")
    def get_audit_logs(
        limit: int = Query(default=100, ge=1, le=500),
        _user: Dict[str, Any] = Depends(require_permission("view_audit_logs")),
    ) -> List[Dict[str, Any]]:
        return db_mgr.get_audit_logs(limit=limit)

    # ------------------------------------------------------------------
    # System Health & Live Monitoring
    # ------------------------------------------------------------------
    @app.get("/api/health")
    def system_health(
        _user: Dict[str, Any] = Depends(get_current_user),
    ) -> Dict[str, Any]:
        snap = proc.get_snapshot()
        m_health = mm.get_health_summary()
        proc_info = psutil.Process(os.getpid())
        sys_mem = psutil.virtual_memory()
        return {
            "database_healthy": db_mgr.is_healthy(),
            "database_dialect": db_mgr.dialect,
            "database_file": str(db_mgr.db_path.name),
            "models": m_health,
            "stream": {
                "status": snap["status"],
                "is_running": snap["is_running"],
                "source_label": snap["source_label"],
                "error_message": snap["error_message"],
                "total_frames_read": snap["total_frames_read"],
                "processed_frames": snap["processed_frames"],
                "skipped_frames": snap["skipped_frames"],
                "processing_fps": snap["processing_fps"],
                "last_inference_ms": snap["last_inference_ms"],
                "last_processed_at": snap["last_processed_at"],
            },
            "resources": {
                "process_ram_mb": round(proc_info.memory_info().rss / (1024 * 1024), 1),
                "system_ram_percent": round(sys_mem.percent, 1),
                "system_ram_used_gb": round(sys_mem.used / (1024**3), 2),
                "system_ram_total_gb": round(sys_mem.total / (1024**3), 2),
            },
        }

    @app.get("/api/monitoring/samples")
    def list_samples(
        _user: Dict[str, Any] = Depends(get_current_user),
    ) -> List[str]:
        if not SAMPLE_VIDEOS_DIR.exists():
            return []
        return sorted(
            p.name
            for p in SAMPLE_VIDEOS_DIR.iterdir()
            if p.is_file() and p.suffix.lower() in SUPPORTED_VIDEO_EXTENSIONS
        )

    @app.get("/api/monitoring/status")
    def monitoring_status(
        _user: Dict[str, Any] = Depends(get_current_user),
    ) -> Dict[str, Any]:
        snap = proc.get_snapshot()
        snap.pop("frame_rgb", None)
        return snap

    @app.post("/api/monitoring/start")
    def start_monitoring(
        req: StartMonitoringRequest,
        user: Dict[str, Any] = Depends(require_permission("monitor_video")),
    ) -> Dict[str, Any]:
        src_type = req.source_type
        is_live = False
        if src_type == "Sample Video":
            if not req.sample_name:
                raise HTTPException(status_code=400, detail="sample_name is required.")
            candidate = (SAMPLE_VIDEOS_DIR / req.sample_name).resolve()
            if candidate.parent != SAMPLE_VIDEOS_DIR.resolve():
                raise HTTPException(status_code=400, detail="Invalid sample video name.")
            source: Any = str(candidate)
            label = candidate.name
        elif src_type == "Local Webcam":
            source = int(req.webcam_index)
            label = f"Webcam #{int(req.webcam_index)}"
            is_live = True
        elif src_type == "RTSP / IP Camera URL":
            source = (req.rtsp_url or "").strip()
            label = source or "RTSP Stream"
            is_live = True
        else:
            raise HTTPException(status_code=400, detail=f"Unsupported source_type: {src_type}")

        ok, msg = proc.start(source, label, is_live=is_live)
        if not ok:
            raise HTTPException(status_code=400, detail=msg)
        db_mgr.insert_audit_log(user["username"], user["role"], "START_STREAM", label)
        return {"started": True, "message": msg, "source_label": label}

    @app.post("/api/monitoring/upload")
    async def upload_and_start(
        file: UploadFile = File(...),
        user: Dict[str, Any] = Depends(require_permission("monitor_video")),
    ) -> Dict[str, Any]:
        suffix = Path(file.filename or "upload.mp4").suffix.lower()
        if suffix not in SUPPORTED_VIDEO_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported extension '{suffix}'. Allowed: {SUPPORTED_VIDEO_EXTENSIONS}",
            )
        prev = app.state.uploaded_temp_path
        if prev and Path(prev).exists():
            try:
                Path(prev).unlink()
            except Exception:
                pass
        # Stream the upload to disk in chunks (never load a whole video into
        # RAM). Reject oversized files with a clear message instead of a
        # proxy/timeout failure (observed on Hugging Face free stages).
        max_bytes = 512 * 1024 * 1024
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
        total = 0
        try:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    tmp.close()
                    Path(tmp.name).unlink(missing_ok=True)
                    raise HTTPException(
                        status_code=413,
                        detail="Video file exceeds the 512 MB upload limit. "
                        "Please trim the clip or compress it (720p H.264 recommended).",
                    )
                tmp.write(chunk)
        finally:
            tmp.close()
        if total == 0:
            Path(tmp.name).unlink(missing_ok=True)
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")
        app.state.uploaded_temp_path = tmp.name

        ok, msg = proc.start(tmp.name, file.filename or "Uploaded Video", is_live=False)
        if not ok:
            raise HTTPException(status_code=400, detail=msg)
        db_mgr.insert_audit_log(
            user["username"],
            user["role"],
            "UPLOAD_AND_START_STREAM",
            file.filename or "upload",
        )
        return {"started": True, "message": msg, "source_label": file.filename}

    @app.post("/api/monitoring/stop")
    def stop_monitoring(
        user: Dict[str, Any] = Depends(require_permission("monitor_video")),
    ) -> Dict[str, Any]:
        proc.stop()
        db_mgr.insert_audit_log(user["username"], user["role"], "STOP_STREAM", proc.source_label)
        return {"stopped": True}

    @app.post("/api/monitoring/reset")
    def reset_monitoring(
        user: Dict[str, Any] = Depends(require_permission("monitor_video")),
    ) -> Dict[str, Any]:
        proc.reset()
        db_mgr.insert_audit_log(user["username"], user["role"], "RESET_STREAM", "VideoProcessor")
        return {"reset": True}

    @app.post("/api/monitoring/pause")
    def pause_monitoring(
        _user: Dict[str, Any] = Depends(require_permission("monitor_video")),
    ) -> Dict[str, Any]:
        return {"paused": proc.pause()}

    @app.post("/api/monitoring/resume")
    def resume_monitoring(
        _user: Dict[str, Any] = Depends(require_permission("monitor_video")),
    ) -> Dict[str, Any]:
        return {"resumed": proc.resume()}

    @app.post("/api/monitoring/replay")
    def replay_monitoring(
        user: Dict[str, Any] = Depends(require_permission("monitor_video")),
    ) -> Dict[str, Any]:
        ok, msg = proc.replay()
        if not ok:
            raise HTTPException(status_code=400, detail=msg)
        db_mgr.insert_audit_log(user["username"], user["role"], "REPLAY_STREAM", proc.source_label)
        return {"replayed": True, "message": msg}

    @app.post("/api/monitoring/seek")
    def seek_monitoring(
        req: SeekRequest,
        _user: Dict[str, Any] = Depends(require_permission("monitor_video")),
    ) -> Dict[str, Any]:
        ok = proc.seek(req.seconds)
        if not ok:
            raise HTTPException(
                status_code=400,
                detail="Seek is only supported for recorded or uploaded video files.",
            )
        return {"seeked_to": req.seconds}

    @app.post("/api/monitoring/playback")
    def update_playback_options(
        req: PlaybackOptionsRequest,
        _user: Dict[str, Any] = Depends(require_permission("monitor_video")),
    ) -> Dict[str, Any]:
        return proc.set_playback_options(loop=req.loop, speed=req.speed)

    @app.get("/api/monitoring/source-video")
    def get_source_video(token: Optional[str] = Query(default=None)) -> FileResponse:
        _extract_ws_or_img_user(token)
        src_path = proc.get_source_file_path()
        if src_path is None:
            raise HTTPException(status_code=404, detail="No recorded video file is currently loaded.")
        playable_path, media_type = _get_browser_playable_video(src_path)
        return FileResponse(str(playable_path), media_type=media_type)

    @app.get("/api/monitoring/frame.jpg")
    def get_latest_frame_jpeg(token: Optional[str] = Query(default=None)) -> Response:
        _extract_ws_or_img_user(token)
        snap = proc.get_snapshot()
        frame_rgb = snap.get("frame_rgb")
        if frame_rgb is None:
            raise HTTPException(status_code=404, detail="No frame available yet.")
        bgr = cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2BGR)
        ok, buf = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        if not ok:
            raise HTTPException(status_code=500, detail="JPEG encoding failed.")
        return Response(content=buf.tobytes(), media_type="image/jpeg")

    def _mjpeg_stream_for(worker: VideoProcessor) -> StreamingResponse:
        async def _frame_generator() -> AsyncGenerator[bytes, None]:
            last_sent_count = -1
            while True:
                snap = worker.get_snapshot()
                frame_rgb = snap.get("frame_rgb")
                processed_count = snap.get("processed_frames", 0)
                if frame_rgb is not None and processed_count != last_sent_count:
                    last_sent_count = processed_count
                    bgr = cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2BGR)
                    ok, buf = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
                    if ok:
                        jpg_bytes = buf.tobytes()
                        yield (
                            b"--frame\r\n"
                            b"Content-Type: image/jpeg\r\n"
                            + f"Content-Length: {len(jpg_bytes)}\r\n\r\n".encode("ascii")
                            + jpg_bytes
                            + b"\r\n"
                        )
                await asyncio.sleep(0.08)

        return StreamingResponse(
            _frame_generator(),
            media_type="multipart/x-mixed-replace; boundary=frame",
        )

    @app.get("/api/monitoring/stream.mjpg")
    async def stream_mjpeg(token: Optional[str] = Query(default=None)) -> StreamingResponse:
        _extract_ws_or_img_user(token)
        return _mjpeg_stream_for(proc)

    @app.websocket("/api/ws/telemetry")
    async def telemetry_websocket(
        websocket: WebSocket,
        token: Optional[str] = Query(default=None),
    ) -> None:
        try:
            _extract_ws_or_img_user(token)
        except HTTPException:
            await websocket.close(code=1008)
            return

        await websocket.accept()
        try:
            while True:
                snap = proc.get_snapshot()
                snap.pop("frame_rgb", None)
                await websocket.send_json(snap)
                await asyncio.sleep(0.4)
        except WebSocketDisconnect:
            return
        except Exception:
            try:
                await websocket.close()
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Camera registry (M3)
    # ------------------------------------------------------------------
    def _resolve_camera_source(
        source_type: str, source_ref: Optional[str]
    ) -> Tuple[Any, str, bool]:
        if source_type == "Sample Video":
            name = Path(source_ref or "").name
            candidate = (SAMPLE_VIDEOS_DIR / name).resolve()
            if candidate.parent != SAMPLE_VIDEOS_DIR.resolve() or not candidate.exists():
                raise HTTPException(status_code=400, detail=f"Sample video not found: {name}")
            return str(candidate), candidate.name, False
        if source_type == "Local Webcam":
            try:
                idx = int(source_ref) if source_ref not in (None, "") else 0
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail="Webcam source_ref must be an index.")
            return idx, f"Webcam #{idx}", True
        if source_type == "RTSP / IP Camera URL":
            url = (source_ref or "").strip()
            scheme = url.split("://", 1)[0].lower() if "://" in url else ""
            if scheme not in ("rtsp", "rtmp", "http", "https"):
                raise HTTPException(
                    status_code=400,
                    detail="RTSP/IP source must be an rtsp/rtmp/http(s) URL.",
                )
            return url, _mask_source_ref(url) or "RTSP Stream", True
        if source_type == "Uploaded Video":
            rel = (source_ref or "").strip()
            candidate = Path(rel)
            if not candidate.is_absolute():
                candidate = BASE_DIR / candidate
            if not candidate.exists() or candidate.suffix.lower() not in SUPPORTED_VIDEO_EXTENSIONS:
                raise HTTPException(status_code=400, detail="Uploaded video file not found.")
            return str(candidate), candidate.name, False
        raise HTTPException(status_code=400, detail=f"Unsupported camera source_type: {source_type}")

    def _probe_camera_source(source: Any) -> Tuple[bool, str, float]:
        started = time.monotonic()
        result: Dict[str, Any] = {"ok": False, "detail": "no frame", "fps": 0.0}

        def _run() -> None:
            cap = cv2.VideoCapture(source)
            try:
                if not cap.isOpened():
                    result["detail"] = "Could not open source"
                    return
                result["fps"] = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
                ok, frame = cap.read()
                result["ok"] = bool(ok and frame is not None and frame.size > 0)
                result["detail"] = "Frame read OK" if result["ok"] else "No readable frame"
            except Exception as exc:  # noqa: BLE001
                result["detail"] = f"Probe error: {exc}"
            finally:
                cap.release()

        worker = threading.Thread(target=_run, daemon=True)
        worker.start()
        worker.join(timeout=6.0)
        latency_ms = round((time.monotonic() - started) * 1000.0, 1)
        if worker.is_alive():
            return False, "Connection timed out after 6s", latency_ms
        return bool(result["ok"]), str(result["detail"]), latency_ms

    @app.get("/api/cameras")
    def list_cameras(
        _user: Dict[str, Any] = Depends(require_permission("view_cameras")),
    ) -> List[Dict[str, Any]]:
        return [_camera_public(c) for c in db_mgr.list_cameras()]

    @app.post("/api/cameras", status_code=status.HTTP_201_CREATED)
    def create_camera(
        req: CameraPayload,
        user: Dict[str, Any] = Depends(require_permission("manage_cameras")),
    ) -> Dict[str, Any]:
        # Validate the source resolves (does not mark the camera Online).
        _resolve_camera_source(req.source_type, req.source_ref)
        try:
            cam = db_mgr.create_camera(
                {
                    "name": req.name.strip(),
                    "source_type": req.source_type,
                    "source_ref": req.source_ref,
                    "enabled": req.enabled,
                    "status": "Offline",
                }
            )
        except Exception as exc:
            raise HTTPException(status_code=409, detail=f"Could not create camera: {exc}")
        db_mgr.insert_audit_log(user["username"], user["role"], "CREATE_CAMERA", cam["name"])
        return _camera_public(cam)

    @app.get("/api/cameras/{camera_id}")
    def get_camera(
        camera_id: str,
        _user: Dict[str, Any] = Depends(require_permission("view_cameras")),
    ) -> Dict[str, Any]:
        cam = db_mgr.get_camera(camera_id)
        if cam is None:
            raise HTTPException(status_code=404, detail="Camera not found.")
        return _camera_public(cam)

    @app.put("/api/cameras/{camera_id}")
    def update_camera(
        camera_id: str,
        req: CameraUpdatePayload,
        user: Dict[str, Any] = Depends(require_permission("manage_cameras")),
    ) -> Dict[str, Any]:
        existing = db_mgr.get_camera(camera_id)
        if existing is None:
            raise HTTPException(status_code=404, detail="Camera not found.")
        updates = {k: v for k, v in req.model_dump().items() if v is not None}
        if "source_type" in updates or "source_ref" in updates:
            _resolve_camera_source(
                updates.get("source_type", existing["source_type"]),
                updates.get("source_ref", existing.get("source_ref")),
            )
            updates["status"] = "Offline"  # source changed: must re-verify before Online
        updated = db_mgr.update_camera(camera_id, updates)
        db_mgr.insert_audit_log(user["username"], user["role"], "UPDATE_CAMERA", camera_id)
        return _camera_public(updated or existing)

    @app.delete("/api/cameras/{camera_id}")
    def delete_camera(
        camera_id: str,
        user: Dict[str, Any] = Depends(require_permission("manage_cameras")),
    ) -> Dict[str, Any]:
        if not db_mgr.delete_camera(camera_id):
            raise HTTPException(status_code=404, detail="Camera not found.")
        db_mgr.insert_audit_log(user["username"], user["role"], "DELETE_CAMERA", camera_id)
        return {"deleted": camera_id}

    @app.post("/api/cameras/{camera_id}/test-connection")
    def test_camera_connection(
        camera_id: str,
        user: Dict[str, Any] = Depends(require_permission("view_cameras")),
    ) -> Dict[str, Any]:
        cam = db_mgr.get_camera(camera_id)
        if cam is None:
            raise HTTPException(status_code=404, detail="Camera not found.")
        if not cam.get("enabled"):
            db_mgr.record_camera_health(camera_id, "Offline", detail="Camera disabled")
            return {"camera_id": camera_id, "online": False, "detail": "Camera disabled"}
        source, _label, _is_live = _resolve_camera_source(
            cam["source_type"], cam.get("source_ref")
        )
        ok, detail, latency_ms = _probe_camera_source(source)
        status_str = "Online" if ok else "Offline"
        db_mgr.record_camera_health(camera_id, status_str, latency_ms=latency_ms, detail=detail)
        db_mgr.insert_audit_log(
            user["username"], user["role"], "TEST_CAMERA_CONNECTION", cam["name"],
            f"online={ok} latency_ms={latency_ms}",
        )
        return {
            "camera_id": camera_id,
            "online": ok,
            "status": status_str,
            "detail": detail,
            "latency_ms": latency_ms,
        }

    @app.get("/api/cameras/{camera_id}/health")
    def get_camera_health(
        camera_id: str,
        limit: int = Query(default=50, ge=1, le=500),
        _user: Dict[str, Any] = Depends(require_permission("view_cameras")),
    ) -> List[Dict[str, Any]]:
        if db_mgr.get_camera(camera_id) is None:
            raise HTTPException(status_code=404, detail="Camera not found.")
        return db_mgr.get_camera_health(camera_id, limit=limit)

    @app.post("/api/cameras/{camera_id}/start-monitoring")
    def start_camera_monitoring(
        camera_id: str,
        user: Dict[str, Any] = Depends(require_permission("monitor_video")),
    ) -> Dict[str, Any]:
        cam = db_mgr.get_camera(camera_id)
        if cam is None:
            raise HTTPException(status_code=404, detail="Camera not found.")
        if not cam.get("enabled"):
            raise HTTPException(status_code=400, detail="Camera is disabled.")
        source, label, is_live = _resolve_camera_source(
            cam["source_type"], cam.get("source_ref")
        )
        ok, msg = proc.start(source, label, is_live=is_live)
        if not ok:
            db_mgr.record_camera_health(camera_id, "Offline", detail=msg)
            raise HTTPException(status_code=400, detail=msg)
        db_mgr.record_camera_health(camera_id, "Online", detail="Monitoring started")
        db_mgr.insert_audit_log(user["username"], user["role"], "START_CAMERA_MONITORING", cam["name"])
        return {"started": True, "message": msg, "source_label": label, "camera_id": camera_id}

    @app.post("/api/cameras/{camera_id}/stop-monitoring")
    def stop_camera_monitoring(
        camera_id: str,
        user: Dict[str, Any] = Depends(require_permission("monitor_video")),
    ) -> Dict[str, Any]:
        cam = db_mgr.get_camera(camera_id)
        if cam is None:
            raise HTTPException(status_code=404, detail="Camera not found.")
        proc.stop()
        db_mgr.record_camera_health(camera_id, "Offline", detail="Monitoring stopped")
        db_mgr.insert_audit_log(user["username"], user["role"], "STOP_CAMERA_MONITORING", cam["name"])
        return {"stopped": True, "camera_id": camera_id}

    # ------------------------------------------------------------------
    # Multi-stream concurrent pool (bounded by FESTIVALGUARD_MAX_ACTIVE_STREAMS)
    # ------------------------------------------------------------------
    @app.get("/api/streams")
    def list_streams(
        _user: Dict[str, Any] = Depends(get_current_user),
    ) -> Dict[str, Any]:
        return pool.summary()

    @app.post("/api/streams/{camera_id}/start")
    def start_pooled_stream(
        camera_id: str,
        user: Dict[str, Any] = Depends(require_permission("monitor_video")),
    ) -> Dict[str, Any]:
        cam = db_mgr.get_camera(camera_id)
        if cam is None:
            raise HTTPException(status_code=404, detail="Camera not found.")
        if not cam.get("enabled"):
            raise HTTPException(status_code=400, detail="Camera is disabled.")
        source, label, is_live = _resolve_camera_source(
            cam["source_type"], cam.get("source_ref")
        )
        ok, msg = pool.start_stream(camera_id, cam["name"], source, label, is_live=is_live)
        if not ok:
            db_mgr.record_camera_health(camera_id, "Offline", detail=msg)
            raise HTTPException(status_code=400, detail=msg)
        db_mgr.record_camera_health(camera_id, "Online", detail="Pooled stream started")
        db_mgr.insert_audit_log(user["username"], user["role"], "START_POOLED_STREAM", cam["name"])
        return {"started": True, "camera_id": camera_id, "message": msg, **pool.summary()}

    @app.post("/api/streams/{camera_id}/stop")
    def stop_pooled_stream(
        camera_id: str,
        user: Dict[str, Any] = Depends(require_permission("monitor_video")),
    ) -> Dict[str, Any]:
        stopped = pool.stop_stream(camera_id)
        if not stopped:
            raise HTTPException(status_code=404, detail="Active pooled stream not found.")
        db_mgr.record_camera_health(camera_id, "Offline", detail="Pooled stream stopped")
        db_mgr.insert_audit_log(user["username"], user["role"], "STOP_POOLED_STREAM", camera_id)
        return {"stopped": True, "camera_id": camera_id, **pool.summary()}

    @app.get("/api/streams/{camera_id}/stream.mjpg")
    async def stream_pooled_mjpeg(
        camera_id: str,
        token: Optional[str] = Query(default=None),
    ) -> StreamingResponse:
        _extract_ws_or_img_user(token)
        worker = pool.get_worker(camera_id)
        if worker is None:
            raise HTTPException(status_code=404, detail="Pooled stream not running.")
        return _mjpeg_stream_for(worker)

    # ------------------------------------------------------------------
    # Analytics, datasets & model registry (M7, disk/DB-backed, no fabrication)
    # ------------------------------------------------------------------
    @app.get("/api/analytics/summary")
    def analytics_summary(
        date_from: Optional[str] = Query(default=None),
        date_to: Optional[str] = Query(default=None),
        camera_name: Optional[str] = Query(default=None),
        zone_name: Optional[str] = Query(default=None),
        incident_type: Optional[str] = Query(default=None),
        severity: Optional[str] = Query(default=None),
        status_filter: Optional[str] = Query(default=None, alias="status"),
        _user: Dict[str, Any] = Depends(get_current_user),
    ) -> Dict[str, Any]:
        return db_mgr.get_analytics_summary(
            date_from=date_from,
            date_to=date_to,
            camera_name=camera_name,
            zone_name=zone_name,
            incident_type=incident_type,
            severity=severity,
            status=status_filter,
        )

    @app.get("/api/analytics/events")
    def analytics_events(
        limit: int = Query(default=100, ge=1, le=1000),
        event_type: Optional[str] = Query(default=None),
        zone_name: Optional[str] = Query(default=None),
        camera_name: Optional[str] = Query(default=None),
        _user: Dict[str, Any] = Depends(get_current_user),
    ) -> List[Dict[str, Any]]:
        return db_mgr.get_detection_events(
            limit=limit, event_type=event_type, zone_name=zone_name, camera_name=camera_name
        )

    @app.get("/api/datasets")
    def list_datasets(
        _user: Dict[str, Any] = Depends(get_current_user),
    ) -> List[Dict[str, Any]]:
        datasets_dir = BASE_DIR / "datasets"
        out: List[Dict[str, Any]] = []
        if not datasets_dir.exists():
            return out
        img_ext = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
        vid_ext = set(SUPPORTED_VIDEO_EXTENSIONS) | {".webm"}
        ann_ext = {".mat", ".json", ".txt", ".xml", ".csv"}
        for ds_dir in sorted(p for p in datasets_dir.iterdir() if p.is_dir()):
            files = [p for p in ds_dir.rglob("*") if p.is_file()]
            images = [p for p in files if p.suffix.lower() in img_ext]
            videos = [p for p in files if p.suffix.lower() in vid_ext]
            annotations = [p for p in files if p.suffix.lower() in ann_ext]
            has_train = any(p.parent.name == "train" for p in images)
            has_val = any(p.parent.name == "val" for p in images)
            total_bytes = sum(p.stat().st_size for p in files)
            out.append(
                {
                    "name": ds_dir.name,
                    "path": f"datasets/{ds_dir.name}",
                    "image_count": len(images),
                    "video_count": len(videos),
                    "annotation_count": len(annotations),
                    "has_train_split": has_train,
                    "has_val_split": has_val,
                    "size_mb": round(total_bytes / (1024 * 1024), 2),
                    "task": "dense crowd counting (ShanghaiTech jpg/mat pairs)"
                    if annotations and any(p.suffix.lower() == ".mat" for p in annotations)
                    else "unknown",
                }
            )
        sample_count = len(
            [p for p in SAMPLE_VIDEOS_DIR.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED_VIDEO_EXTENSIONS]
        ) if SAMPLE_VIDEOS_DIR.exists() else 0
        out.append(
            {
                "name": "sample_videos",
                "path": "sample_videos",
                "image_count": 0,
                "video_count": sample_count,
                "annotation_count": 0,
                "has_train_split": False,
                "has_val_split": False,
                "size_mb": None,
                "task": "demonstration / evaluation clips (expected labels not used for inference)",
            }
        )
        return out

    @app.get("/api/models")
    def list_models(
        _user: Dict[str, Any] = Depends(get_current_user),
    ) -> List[Dict[str, Any]]:
        health = mm.get_health_summary()
        loaded_names = {
            health.get("detection_model", {}).get("model_name"): bool(
                health.get("detection_model", {}).get("loaded")
            ),
            health.get("pose_model", {}).get("model_name"): bool(
                health.get("pose_model", {}).get("loaded")
            ),
        }
        task_map = {
            "yolov8n.pt": "person detection (+ ByteTrack)",
            "yolov8n-pose.pt": "human pose estimation (fall/lying cues)",
            "csrnet_shanghaitech_best.pth": "dense crowd density-map estimation (experimental until evaluated)",
            "csrnet_festival_smoke.pth": "dense crowd density-map estimation (smoke-test weights)",
        }
        out: List[Dict[str, Any]] = []
        models_dir = BASE_DIR / "models"
        if models_dir.exists():
            for p in sorted(models_dir.iterdir()):
                if p.is_file() and p.suffix.lower() in (".pt", ".pth", ".onnx"):
                    out.append(
                        {
                            "name": p.name,
                            "path": f"models/{p.name}",
                            "size_mb": round(p.stat().st_size / (1024 * 1024), 2),
                            "task": task_map.get(p.name, "unknown"),
                            "loaded": loaded_names.get(p.name, False),
                            "device": health.get("device"),
                        }
                    )
        csrnet_status = getattr(proc, "csrnet_status", None)
        if csrnet_status is not None:
            for item in out:
                if item["name"] == csrnet_status.get("model_name"):
                    item["loaded"] = bool(csrnet_status.get("loaded"))
                    item["load_error"] = csrnet_status.get("error")
        return out

    # ------------------------------------------------------------------
    # Zones, Settings & Notifications
    # ------------------------------------------------------------------
    @app.get("/api/zones")
    def get_zones(_user: Dict[str, Any] = Depends(get_current_user)) -> List[Dict[str, Any]]:
        return db_mgr.load_zones()

    @app.put("/api/zones")
    def update_zones(
        zones: List[ZonePayload],
        user: Dict[str, Any] = Depends(require_permission("configure_settings")),
    ) -> List[Dict[str, Any]]:
        allowed_zone_types = {
            "entry_gate", "exit_gate", "walkway", "stage_front",
            "emergency_route", "restricted", "general",
        }
        cleaned = []
        for z in zones:
            item = z.model_dump()
            if item.get("zone_type", "general") not in allowed_zone_types:
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid zone_type '{item.get('zone_type')}'. "
                    f"Allowed: {sorted(allowed_zone_types)}",
                )
            poly = item.get("polygon")
            if poly is not None:
                if len(poly) < 3:
                    raise HTTPException(
                        status_code=400, detail="Polygon zone needs at least 3 points."
                    )
                for pt in poly:
                    if len(pt) != 2 or not all(0.0 <= float(c) <= 1.0 for c in pt):
                        raise HTTPException(
                            status_code=400,
                            detail="Polygon points must be [x,y] within 0..1.",
                        )
            if item["area_sqm"] is not None and item["area_sqm"] <= 0:
                item["area_sqm"] = None
            if item.get("zone_type") in ("walkway", "emergency_route"):
                item["is_pathway"] = True
            cleaned.append(item)
        db_mgr.save_zones(cleaned)
        cfg_now = db_mgr.load_all_settings()
        proc.update_configuration(cfg_now, cleaned)
        pool.update_configuration(cfg_now, cleaned)
        db_mgr.insert_audit_log(
            user["username"], user["role"], "UPDATE_ZONES", f"{len(cleaned)} zones"
        )
        return cleaned

    @app.get("/api/settings")
    def get_settings(_user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
        cfg = db_mgr.load_all_settings()
        return {
            "settings": cfg,
            "notification_readiness": proc.notifier.get_channel_readiness(cfg),
        }

    @app.put("/api/settings")
    def update_settings(
        updates: Dict[str, Any],
        user: Dict[str, Any] = Depends(require_permission("configure_settings")),
    ) -> Dict[str, Any]:
        _validate_settings_updates(updates)
        current = db_mgr.load_all_settings()
        current.update(updates)
        db_mgr.save_all_settings(current)
        proc.update_configuration(current)
        pool.update_configuration(current)
        db_mgr.insert_audit_log(
            user["username"],
            user["role"],
            "UPDATE_SETTINGS",
            ",".join(sorted(updates.keys())[:8]),
        )
        return {
            "settings": current,
            "notification_readiness": proc.notifier.get_channel_readiness(current),
        }

    @app.get("/api/notifications/logs")
    def get_notification_logs(
        limit: int = Query(default=50, ge=1, le=500),
        _user: Dict[str, Any] = Depends(get_current_user),
    ) -> List[Dict[str, Any]]:
        return db_mgr.get_notification_logs(limit=limit)

    @app.post("/api/notifications/test")
    def send_test_notifications(
        user: Dict[str, Any] = Depends(require_permission("configure_settings")),
    ) -> Dict[str, Any]:
        results = proc.notifier.send_test_notifications()
        db_mgr.insert_audit_log(
            user["username"], user["role"], "TEST_NOTIFICATIONS", f"{len(results)} attempts"
        )
        return {"results": results}

    # ------------------------------------------------------------------
    # Incidents, Metrics & Reports
    # ------------------------------------------------------------------
    @app.get("/api/incidents")
    def get_incidents(
        severity: Optional[str] = None,
        incident_type: Optional[str] = None,
        status_filter: Optional[str] = Query(default=None, alias="status"),
        search: Optional[str] = None,
        limit: int = Query(default=250, ge=1, le=1000),
        user: Dict[str, Any] = Depends(get_current_user),
    ) -> Dict[str, Any]:
        can_view_all = has_permission(user["role"], "view_all_incidents")
        assigned_to = None if can_view_all else user["username"]
        items = db_mgr.get_incidents(
            severity=severity,
            incident_type=incident_type,
            status=status_filter,
            assigned_to=assigned_to,
            search=search,
            limit=limit,
        )
        return {
            "incidents": items,
            "response_times": db_mgr.calculate_response_times(),
        }

    @app.post("/api/incidents/{incident_id}/acknowledge")
    def acknowledge_incident(
        incident_id: str,
        user: Dict[str, Any] = Depends(require_permission("acknowledge_incident")),
    ) -> Dict[str, Any]:
        ok = db_mgr.acknowledge_incident(incident_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Open incident not found.")
        db_mgr.insert_audit_log(user["username"], user["role"], "ACKNOWLEDGE_INCIDENT", incident_id)
        return db_mgr.get_incident(incident_id) or {}

    @app.post("/api/incidents/{incident_id}/assign")
    def assign_incident(
        incident_id: str,
        req: AssignIncidentRequest,
        user: Dict[str, Any] = Depends(require_permission("assign_incident")),
    ) -> Dict[str, Any]:
        ok = db_mgr.assign_incident(incident_id, req.assigned_to)
        if not ok:
            raise HTTPException(status_code=404, detail="Active incident not found.")
        db_mgr.insert_audit_log(
            user["username"],
            user["role"],
            "ASSIGN_INCIDENT",
            incident_id,
            f"assigned_to={req.assigned_to}",
        )
        return db_mgr.get_incident(incident_id) or {}

    @app.post("/api/incidents/{incident_id}/resolve")
    def resolve_incident(
        incident_id: str,
        req: ResolveIncidentRequest,
        user: Dict[str, Any] = Depends(require_permission("resolve_incident")),
    ) -> Dict[str, Any]:
        ok = db_mgr.resolve_incident(incident_id, req.resolution_notes)
        if not ok:
            raise HTTPException(status_code=404, detail="Incident not found.")
        db_mgr.insert_audit_log(
            user["username"], user["role"], "RESOLVE_INCIDENT", incident_id, req.resolution_notes
        )
        return db_mgr.get_incident(incident_id) or {}

    @app.post("/api/incidents/{incident_id}/status")
    def set_incident_status(
        incident_id: str,
        req: IncidentStatusRequest,
        user: Dict[str, Any] = Depends(require_permission("acknowledge_incident")),
    ) -> Dict[str, Any]:
        allowed = {"Acknowledged", "Assigned", "In Progress", "Resolved", "Closed", "Dismissed"}
        if req.status not in allowed:
            raise HTTPException(
                status_code=400, detail=f"Unsupported status '{req.status}'. Allowed: {sorted(allowed)}"
            )
        if req.status in ("Assigned", "Closed") and not has_permission(
            user["role"], "assign_incident"
        ):
            raise HTTPException(status_code=403, detail="Role cannot assign/close incidents.")
        if req.status == "Dismissed" and not has_permission(user["role"], "assign_incident"):
            raise HTTPException(
                status_code=403, detail="Only operators/admins can dismiss false positives."
            )
        if req.status == "Assigned" and not (req.assigned_to or "").strip():
            raise HTTPException(status_code=400, detail="assigned_to is required for Assigned.")
        ok = db_mgr.set_incident_status(
            incident_id, req.status, assigned_to=req.assigned_to, notes=req.notes
        )
        if not ok:
            raise HTTPException(status_code=404, detail="Incident not found.")
        db_mgr.insert_audit_log(
            user["username"], user["role"], "INCIDENT_STATUS", incident_id,
            f"status={req.status}",
        )
        return db_mgr.get_incident(incident_id) or {}

    @app.post("/api/incidents/{incident_id}/dismiss")
    def dismiss_incident(
        incident_id: str,
        req: DismissIncidentRequest,
        user: Dict[str, Any] = Depends(require_permission("assign_incident")),
    ) -> Dict[str, Any]:
        if not db_mgr.dismiss_incident(incident_id, req.reason):
            raise HTTPException(status_code=404, detail="Incident not found.")
        db_mgr.insert_audit_log(
            user["username"], user["role"], "DISMISS_INCIDENT", incident_id, req.reason[:200]
        )
        return db_mgr.get_incident(incident_id) or {}

    @app.post("/api/incidents/{incident_id}/notify")
    def escalate_incident_notification(
        incident_id: str,
        user: Dict[str, Any] = Depends(require_permission("send_notifications")),
    ) -> Dict[str, Any]:
        inc = db_mgr.get_incident(incident_id)
        if not inc:
            raise HTTPException(status_code=404, detail="Incident not found.")
        results = proc.notifier.dispatch_sync(inc, force=True)
        db_mgr.insert_audit_log(
            user["username"],
            user["role"],
            "ESCALATE_NOTIFICATION",
            incident_id,
            f"{len(results)} channels",
        )
        return {"results": results}

    @app.get("/api/metrics")
    def get_metrics(
        limit: int = Query(default=500, ge=1, le=2000),
        _user: Dict[str, Any] = Depends(get_current_user),
    ) -> List[Dict[str, Any]]:
        return db_mgr.get_metrics(limit=limit)

    @app.get("/api/reports/pdf")
    def download_pdf_report(
        _user: Dict[str, Any] = Depends(require_permission("export_reports")),
    ) -> Response:
        cfg = db_mgr.load_all_settings()
        metrics = db_mgr.get_metrics(limit=1000)
        incidents = db_mgr.get_incidents(limit=1000)
        resp = db_mgr.calculate_response_times()
        snap = proc.get_snapshot()
        duration_str = snap["telemetry"].get("video_timestamp", "00:00")
        if snap["processed_frames"] == 0 and len(metrics) >= 2:
            try:
                t0 = datetime.strptime(metrics[0]["timestamp"], "%Y-%m-%d %H:%M:%S")
                t1 = datetime.strptime(metrics[-1]["timestamp"], "%Y-%m-%d %H:%M:%S")
                secs = max(0, int((t1 - t0).total_seconds()))
                mins, rem_s = divmod(secs, 60)
                duration_str = f"{mins:02d}:{rem_s:02d}"
            except Exception:
                pass
        frames = snap["processed_frames"] if snap["processed_frames"] > 0 else len(metrics)
        pdf_bytes = generate_safety_report_pdf(
            event_name=str(cfg.get("event_name", EVENT_NAME_DEFAULT)),
            camera_name=str(cfg.get("camera_name", DEFAULT_SETTINGS["camera_name"])),
            monitoring_duration_str=duration_str,
            total_processed_frames=frames,
            metrics=metrics,
            incidents=incidents,
            response_times=resp,
        )
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": 'attachment; filename="FestivalGuard_Safety_Report.pdf"'
            },
        )

    @app.get("/api/reports/incidents.csv")
    def download_incidents_csv(
        _user: Dict[str, Any] = Depends(require_permission("export_reports")),
    ) -> Response:
        csv_bytes = generate_incidents_csv(db_mgr.get_incidents(limit=1000))
        return Response(
            content=csv_bytes,
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="festivalguard_incidents.csv"'},
        )

    @app.get("/api/reports/metrics.csv")
    def download_metrics_csv(
        _user: Dict[str, Any] = Depends(require_permission("export_reports")),
    ) -> Response:
        csv_bytes = generate_metrics_csv(db_mgr.get_metrics(limit=1000))
        return Response(
            content=csv_bytes,
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="festivalguard_metrics.csv"'},
        )

    # Serve production React build if present
    if mount_spa:
        mount_frontend_spa(app)

    return app


app = create_app()
