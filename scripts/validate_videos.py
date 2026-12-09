"""Validate video files (metadata + first-frame readability) and write a manifest.

Scans sample_videos/ and any videos under datasets/. Expected event labels are
recorded as null — they are NOT inferred from filenames and must be annotated
by a human before event-level evaluation is possible.

Usage: .\\.venv\\Scripts\\python.exe scripts/validate_videos.py
Output: datasets/manifests/video_manifest.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2  # noqa: E402

EXTS = {".mp4", ".avi", ".mov", ".mkv", ".webm"}


def probe(path: Path) -> dict:
    cap = cv2.VideoCapture(str(path))
    info = {
        "path": str(path).replace("\\", "/"),
        "filename": path.name,
        "size_bytes": path.stat().st_size,
        "readable": False,
        "fps": None,
        "frame_count": None,
        "width": None,
        "height": None,
        "first_frame_readable": False,
        "scenario_type": None,  # requires human annotation
        "expected_event": None,
        "annotated_start_sec": None,
        "annotated_end_sec": None,
        "validation_status": "unverified",
    }
    try:
        if not cap.isOpened():
            info["validation_status"] = "cannot_open"
            return info
        info["fps"] = float(cap.get(cv2.CAP_PROP_FPS) or 0) or None
        info["frame_count"] = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0) or None
        info["width"] = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0) or None
        info["height"] = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0) or None
        ok, frame = cap.read()
        info["first_frame_readable"] = bool(ok and frame is not None and frame.size > 0)
        info["readable"] = bool(info["first_frame_readable"])
        info["validation_status"] = "readable" if info["readable"] else "no_frame"
    finally:
        cap.release()
    return info


def main() -> int:
    roots = [Path("sample_videos"), Path("datasets")]
    videos: list[Path] = []
    for root in roots:
        if root.exists():
            videos += [p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in EXTS]
    manifest = [probe(p) for p in sorted(set(videos))]
    out = Path("datasets/manifests/video_manifest.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    for row in manifest:
        print(
            f"{row['path']}: {row['validation_status']} "
            f"{row['width']}x{row['height']} fps={row['fps']} frames={row['frame_count']}"
        )
    print(f"\n{len(manifest)} video(s). Manifest: {out}")
    return 0 if manifest and all(r["readable"] for r in manifest) else 1


if __name__ == "__main__":
    raise SystemExit(main())
