"""Export FestivalGuard AI models (YOLOv8n, YOLOv8n-Pose, CSRNet) to ONNX.

Usage:
    .\.venv\Scripts\python.exe scripts\export_onnx.py --imgsz 416 --out-dir models\onnx
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from config import MODELS_DIR  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Export FestivalGuard models to ONNX.")
    parser.add_argument("--imgsz", type=int, default=416, help="Input spatial size (default 416)")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=MODELS_DIR / "onnx",
        help="Output directory for .onnx artifacts",
    )
    parser.add_argument("--dry-run", action="store_true", help="Report available source weights without exporting")
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    yolo_weights = [MODELS_DIR / "yolov8n.pt", MODELS_DIR / "yolov8n-pose.pt"]
    csrnet_weights = MODELS_DIR / "csrnet_shanghaitech_best.pth"

    if args.dry_run:
        for w in [*yolo_weights, csrnet_weights]:
            print(f"{w.name}: {'present' if w.exists() else 'missing'}")
        return 0

    try:
        import onnx  # noqa: F401
    except ImportError:
        print("onnx package is not installed in this environment. Install `onnx` and `onnxruntime` before exporting.")
        return 1

    from ultralytics import YOLO

    for pt_path in yolo_weights:
        if not pt_path.exists():
            print(f"Skipping missing weight: {pt_path}")
            continue
        exported = Path(YOLO(str(pt_path)).export(format="onnx", imgsz=args.imgsz, dynamic=False))
        target = args.out_dir / exported.name
        if exported.resolve() != target.resolve():
            exported.replace(target)
        print(f"Exported {pt_path.name} -> {target}")

    if csrnet_weights.exists():
        import torch
        from detection.csrnet_detector import CSRNet

        ckpt = torch.load(str(csrnet_weights), map_location="cpu", weights_only=True)
        state = ckpt.get("state_dict", ckpt) if isinstance(ckpt, dict) else ckpt
        model = CSRNet()
        model.load_state_dict(state, strict=True)
        model.eval()
        dummy = torch.randn(1, 3, args.imgsz, args.imgsz)
        onnx_path = args.out_dir / "csrnet_shanghaitech.onnx"
        torch.onnx.export(
            model,
            dummy,
            str(onnx_path),
            input_names=["image"],
            output_names=["density_map"],
            opset_version=13,
        )
        print(f"Exported {csrnet_weights.name} -> {onnx_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
