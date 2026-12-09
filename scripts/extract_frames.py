"""Extract frames from a video every N frames (bounded; never loads whole video).

Usage:
    python scripts/extract_frames.py --video sample_videos/demo_festival_clip.mp4 \
        --output outputs/extracted_frames --every 10
Writes frames frame_000001.jpg ... plus manifest.json with source timestamps.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", required=True)
    parser.add_argument("--output", default="outputs/extracted_frames")
    parser.add_argument("--every", type=int, default=10, help="keep every Nth frame")
    args = parser.parse_args()

    cap = cv2.VideoCapture(args.video)
    if not cap.isOpened():
        print(f"Cannot open video: {args.video}", file=sys.stderr)
        return 1
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = []
    idx = 0
    kept = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if idx % max(1, args.every) == 0:
            kept += 1
            name = f"frame_{idx:06d}.jpg"
            cv2.imwrite(str(out_dir / name), frame)
            manifest.append(
                {"file": name, "source_frame": idx, "timestamp_sec": round(idx / fps, 3)}
            )
        idx += 1
    cap.release()
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Read {idx} frames, wrote {kept} to {out_dir} (fps={fps})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
