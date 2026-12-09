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
    CreateUserRequest,
    LoginRequest,
    PlaybackOptionsRequest,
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
    require_permission,
)
from config import (
    APP_NAME,
    APP_SUBTITLE,
    APP_VERSION,
    BASE_DIR,
    DEFAULT_SETTINGS,
    EVENT_NAME_DEFAULT,
    OUTPUTS_DIR,
    SAMPLE_VIDEOS_DIR,
    SNAPSHOTS_DIR,
    SUPPORTED_VIDEO_EXTENSIONS,
)
from core.model_manager import ModelManager
from detection.video_processor import VideoProcessor
from utils.auth import (
    ROLE_PERMISSIONS,
    ROLES,
    authenticate_user,
    hash_password,
    has_permission,
    seed_users_from_env,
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

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
        yield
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

    @app.get("/healthz", include_in_schema=False)
    def liveness_probe() -> Dict[str, str]:
        """Lightweight unauthenticated health probe for Docker and cloud load balancers."""
        return {"status": "ok", "version": APP_VERSION}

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
        token = create_access_token(req.username.strip(), "Admin")
        return {
            "access_token": token,
            "token_type": "bearer",
            "expires_in_minutes": get_jwt_expire_minutes(),
            "user": {
                "username": req.username.strip(),
                "role": "Admin",
                "permissions": ROLE_PERMISSIONS["Admin"],
            },
        }

    @app.post("/api/auth/login")
    def login(req: LoginRequest) -> Dict[str, Any]:
        user = authenticate_user(db_mgr, req.username, req.password)
        if not user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid username or password",
            )
        role = user["role"]
        token = create_access_token(user["username"], role)
        db_mgr.insert_audit_log(user["username"], role, "LOGIN", user["username"])
        return {
            "access_token": token,
            "token_type": "bearer",
            "expires_in_minutes": get_jwt_expire_minutes(),
            "user": {
                "username": user["username"],
                "role": role,
                "permissions": ROLE_PERMISSIONS.get(role, {}),
            },
        }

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
        _user: Dict[str, Any] = Depends(require_permission("view_all_incidents")),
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
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
        content = await file.read()
        tmp.write(content)
        tmp.flush()
        tmp.close()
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

    @app.get("/api/monitoring/stream.mjpg")
    async def stream_mjpeg(token: Optional[str] = Query(default=None)) -> StreamingResponse:
        _extract_ws_or_img_user(token)

        async def _frame_generator() -> AsyncGenerator[bytes, None]:
            last_sent_count = -1
            while True:
                snap = proc.get_snapshot()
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
        cleaned = []
        for z in zones:
            item = z.model_dump()
            if item["area_sqm"] is not None and item["area_sqm"] <= 0:
                item["area_sqm"] = None
            cleaned.append(item)
        db_mgr.save_zones(cleaned)
        proc.update_configuration(db_mgr.load_all_settings(), cleaned)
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
        current = db_mgr.load_all_settings()
        current.update(updates)
        db_mgr.save_all_settings(current)
        proc.update_configuration(current)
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
