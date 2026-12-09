"""Measured model evaluation — no fabricated metrics.

Reports:
1. CSRNet crowd-count MAE/RMSE/bias against ShanghaiTech ground-truth point
   counts (.mat files in datasets/festival_crowd) for the configured checkpoint.
2. YOLO person-detector smoke counts on the Ultralytics bus.jpg asset and on
   sampled frames of the demo clip (no ground truth -> precision/recall are
   reported as NOT EVALUATED, never invented).
3. End-to-end VideoProcessor per-frame latency on the demo clip (CPU here).

Usage:
    .\\.venv\\Scripts\\python.exe scripts/evaluate_models.py [--max-samples 32] [--split val]
Output JSON: outputs/evaluation/evaluation_<timestamp>.json
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2  # noqa: E402
import numpy as np  # noqa: E402


def find_pairs(split: str) -> list[tuple[Path, Path]]:
    base = Path("datasets/festival_crowd/images") / split
    img_dir, gt_dir = base / "images", base / "ground_truth"
    pairs = []
    if img_dir.exists() and gt_dir.exists():
        for img in sorted(img_dir.glob("*.jpg")):
            gt = gt_dir / f"GT_{img.name.replace('.jpg', '.mat')}"
            if gt.exists():
                pairs.append((img, gt))
    return pairs


def gt_count(mat_path: Path) -> int:
    from scipy.io import loadmat

    data = loadmat(str(mat_path))
    pts = data["image_info"][0, 0][0, 0][0]
    return int(len(pts))


def evaluate_csrnet(max_samples: int, split: str) -> dict:
    from detection.csrnet_detector import CSRNetDetector

    pairs = find_pairs(split)
    detector = CSRNetDetector()
    if not detector.load():
        return {
            "available": False,
            "error": detector.status.get("error"),
            "split": split,
            "samples": 0,
        }
    sample_pairs = pairs[:max_samples]
    errors, latencies = [], []
    rows = []
    for img_path, mat_path in sample_pairs:
        frame = cv2.imread(str(img_path))
        if frame is None:
            continue
        truth = gt_count(mat_path)
        t0 = time.perf_counter()
        result = detector.estimate(frame)
        latencies.append((time.perf_counter() - t0) * 1000.0)
        if not result.get("available"):
            continue
        pred = float(result["estimated_count"])
        errors.append(pred - truth)
        rows.append({"image": img_path.name, "gt_count": truth, "pred_count": round(pred, 2)})
    if not errors:
        return {"available": True, "split": split, "samples": 0, "error": "no usable pairs"}
    mae = float(np.mean(np.abs(errors)))
    rmse = float(math.sqrt(float(np.mean(np.square(errors)))))
    return {
        "available": True,
        "model": detector.status["model_name"],
        "split": split,
        "dataset": "ShanghaiTech (datasets/festival_crowd)",
        "samples": len(errors),
        "mae": round(mae, 3),
        "rmse": round(rmse, 3),
        "bias_mean_signed_error": round(float(np.mean(errors)), 3),
        "mean_gt_count": round(float(np.mean([r["gt_count"] for r in rows])), 2),
        "mean_pred_count": round(float(np.mean([r["pred_count"] for r in rows])), 2),
        "mean_latency_ms": round(float(np.mean(latencies)), 1) if latencies else None,
        "samples_detail": rows[:10],
        "note": "Count = sum of predicted density map vs .mat point count. "
        "Small-sample CPU measurement; see docs/model_evaluation.md.",
    }


def evaluate_yolo_smoke() -> dict:
    from core.model_manager import ModelManager
    from detection.crowd_detector import CrowdDetector

    mm = ModelManager()
    model = mm.load_detection_model()
    result: dict = {"device": mm.device, "model_loaded": model is not None}
    if model is None:
        result["error"] = mm.det_status.get("error")
        return result
    detector = CrowdDetector()
    clip = Path("sample_videos/demo_festival_clip.mp4")
    counts = []
    if clip.exists():
        cap = cv2.VideoCapture(str(clip))
        idx = 0
        while len(counts) < 5:
            ok, frame = cap.read()
            if not ok:
                break
            if idx % 10 == 0:
                res = detector.detect(model=model, frame_bgr=frame, use_tracking=False)
                counts.append(res["person_count"])
            idx += 1
        cap.release()
    result["demo_clip_person_counts_sampled"] = counts
    result["precision_recall"] = "NOT EVALUATED (no bounding-box ground truth for demo clip)"
    return result


def evaluate_pipeline_latency() -> dict:
    from core.model_manager import ModelManager
    from detection.video_processor import VideoProcessor
    from utils.database import DatabaseManager

    clip = Path("sample_videos/demo_festival_clip.mp4")
    if not clip.exists():
        return {"available": False, "error": "demo clip missing"}
    mm = ModelManager()
    db = DatabaseManager(Path("outputs/evaluation/pipeline_eval.db"))
    proc = VideoProcessor(db=db, model_manager=mm)
    proc.settings["enable_fall"] = False  # pose off: isolate detection+motion latency honestly
    det_model = mm.load_detection_model()
    cap = cv2.VideoCapture(str(clip))
    latencies, counts = [], []
    logic_t = 0.0
    for _ in range(8):
        ok, frame = cap.read()
        if not ok:
            break
        logic_t += 0.5
        t0 = time.perf_counter()
        tel = proc.process_single_frame(
            frame, det_model=det_model, pose_model=None,
            logic_time=logic_t, persist_metric=False,
        )
        latencies.append((time.perf_counter() - t0) * 1000.0)
        counts.append(tel["people_count"])
    cap.release()
    proc.reset()
    db.close()
    return {
        "available": bool(latencies),
        "frames": len(latencies),
        "mean_latency_ms": round(float(np.mean(latencies)), 1) if latencies else None,
        "median_latency_ms": round(float(np.median(latencies)), 1) if latencies else None,
        "effective_processing_fps": round(1000.0 / float(np.mean(latencies)), 2) if latencies else None,
        "people_counts": counts,
        "note": "process_single_frame with pose disabled; includes detection, zones, "
        "pathway, optical flow, risk/alert evaluation. CPU device unless CUDA present.",
        "device": mm.device,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-samples", type=int, default=32, help="CSRNet ShanghaiTech samples")
    parser.add_argument("--split", default="val", choices=["val", "train"])
    parser.add_argument("--skip-pipeline", action="store_true")
    args = parser.parse_args()

    report = {
        "csrnet": evaluate_csrnet(args.max_samples, args.split),
        "yolo_smoke": evaluate_yolo_smoke(),
    }
    if not args.skip_pipeline:
        report["pipeline_latency"] = evaluate_pipeline_latency()

    out_dir = Path("outputs/evaluation")
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    out_path = out_dir / f"evaluation_{ts}.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2)[:4000])
    print(f"\nSaved: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
