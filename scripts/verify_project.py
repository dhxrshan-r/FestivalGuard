"""Local verification: environment, DB/Alembic, models, datasets, API smoke,
inference smoke, frontend build presence, sensitive-file hygiene.

Exits non-zero if any MANDATORY check fails. Optional checks (live PostgreSQL
server, frontend rebuild) are reported but only fail with the matching flag:
    --require-postgres   fail if DATABASE_URL is not PostgreSQL or unreachable
    --build-frontend     run `npm run build` and require dist/index.html

Usage:
    .\\.venv\\Scripts\\python.exe scripts/verify_project.py
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

FAILURES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    status = "PASS" if ok else "FAIL"
    print(f"[{status}] {name}" + (f" — {detail}" if detail else ""))
    if not ok:
        FAILURES.append(name)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-postgres", action="store_true")
    parser.add_argument("--build-frontend", action="store_true")
    args = parser.parse_args()

    # Load config first so YOLO_CONFIG_DIR stays inside the workspace
    import config  # noqa: F401

    # Python environment / dependencies
    check("python_version", sys.version_info >= (3, 10), sys.version.split()[0])
    for mod in ("fastapi", "sqlalchemy", "alembic", "argon2", "psycopg", "cv2", "ultralytics", "torch"):
        try:
            __import__(mod)
            check(f"import_{mod}", True)
        except Exception as exc:  # noqa: BLE001
            check(f"import_{mod}", False, str(exc))

    # Database: connectivity + Alembic head applied (additive, preserves data)
    from utils.database import DatabaseManager

    db = DatabaseManager()
    try:
        check("database_healthy", db.is_healthy(), f"dialect={db.dialect}")
        if args.require_postgres:
            check("postgres_selected", db.dialect == "postgresql", f"dialect={db.dialect}")
    finally:
        db.close()
    alembic_proc = subprocess.run(
        [sys.executable, "-m", "alembic", "current"],
        capture_output=True, text=True, timeout=120,
    )
    check("alembic_current", alembic_proc.returncode == 0, (alembic_proc.stdout or alembic_proc.stderr).strip()[:120])

    # Models present (never overwritten/downloaded by the verifier)
    from config import MODELS_DIR

    for name in ("yolov8n.pt", "yolov8n-pose.pt"):
        p = MODELS_DIR / name
        check(f"model_{name}", p.exists() and p.stat().st_size > 0, f"{p.stat().st_size if p.exists() else 0} bytes")
    csrnet = MODELS_DIR / "csrnet_shanghaitech_best.pth"
    check("model_csrnet_optional", csrnet.exists(), "optional dense model")

    # Datasets present
    pairs = len(list(Path("datasets/festival_crowd/images").rglob("*.jpg")))
    check("dataset_images_present", pairs > 0, f"{pairs} jpg under datasets/festival_crowd/images")
    clip = Path("sample_videos/demo_festival_clip.mp4")
    check("sample_video_present", clip.exists())

    # Backend API smoke on an isolated temp DB (no operator data touched)
    import tempfile

    from fastapi.testclient import TestClient

    from api.main import create_app
    from core.model_manager import ModelManager
    from detection.video_processor import VideoProcessor

    with tempfile.TemporaryDirectory() as tmp:
        tmp_db = DatabaseManager(Path(tmp) / "verify.db")
        mm = ModelManager()
        proc = VideoProcessor(db=tmp_db, model_manager=mm)
        client = TestClient(create_app(db=tmp_db, model_manager=mm, processor=proc, mount_spa=False))
        with client:
            check("api_healthz", client.get("/healthz").status_code == 200)
            check("api_auth_status", client.get("/api/auth/status").status_code == 200)
            check("api_protected_requires_auth", client.get("/api/health").status_code == 401)
        proc.reset()
        tmp_db.close()

    # Inference smoke (real models, real frame; counts may legitimately be 0)
    try:
        import cv2

        from core.model_manager import ModelManager
        from detection.csrnet_detector import CSRNetDetector
        from detection.crowd_detector import CrowdDetector

        mm = ModelManager()
        model = mm.load_detection_model()
        check("yolo_loads", model is not None, str(mm.det_status.get("error") or ""))
        if model is not None and clip.exists():
            cap = cv2.VideoCapture(str(clip))
            ok, frame = cap.read()
            cap.release()
            res = CrowdDetector().detect(model=model, frame_bgr=frame, use_tracking=False)
            check("yolo_inference_smoke", ok and isinstance(res["person_count"], int),
                  f"people_count={res.get('person_count')}")
        detector = CSRNetDetector()
        if detector.load():
            frame = cv2.imread(str(clip))  # None for video; use zeros fallback below
            test_frame = frame if frame is not None else __import__("numpy").zeros((240, 320, 3), dtype="uint8")
            out = detector.estimate(test_frame)
            check("csrnet_inference_smoke", out.get("available") is True,
                  f"estimated_count={out.get('estimated_count')}")
        else:
            print(f"[SKIP] csrnet_inference_smoke — {detector.status.get('error')}")
    except Exception as exc:  # noqa: BLE001
        check("inference_smoke", False, str(exc))

    # Frontend build
    dist_index = Path("frontend/dist/index.html")
    if args.build_frontend:
        proc_build = subprocess.run(
            ["npm", "run", "build"], cwd="frontend", capture_output=True, text=True, timeout=600
        )
        check("frontend_build", proc_build.returncode == 0 and dist_index.exists())
    else:
        check("frontend_dist_present", dist_index.exists(), "run with --build-frontend to rebuild")

    # Sensitive-file hygiene: .env must not be tracked by git
    tracked = subprocess.run(
        ["git", "ls-files", ".env"], capture_output=True, text=True, timeout=30
    )
    check("env_not_tracked", tracked.stdout.strip() == "", tracked.stdout.strip())

    print(f"\n{len(FAILURES)} mandatory failure(s): {FAILURES}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
