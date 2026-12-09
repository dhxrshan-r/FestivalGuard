"""Validate dataset pairing/splits on disk (read-only; never modifies data).

For ShanghaiTech pairs: every IMG_n.jpg under images/{train,val}/images must
have GT_IMG_n.mat under images/{train,val}/ground_truth.
Output: datasets/manifests/dataset_validation.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main() -> int:
    base = Path("datasets/festival_crowd/images")
    report: dict = {"splits": {}, "ok": True}
    for split in ("train", "val"):
        img_dir, gt_dir = base / split / "images", base / split / "ground_truth"
        images = sorted(img_dir.glob("*.jpg")) if img_dir.exists() else []
        gts = sorted(gt_dir.glob("*.mat")) if gt_dir.exists() else []
        missing_gt = [
            p.name for p in images if not (gt_dir / f"GT_{p.stem}.mat").exists()
        ]
        orphan_gt = [
            g.name
            for g in gts
            if not (img_dir / f"{g.stem.replace('GT_', '')}.jpg").exists()
        ]
        split_ok = not missing_gt and not orphan_gt and len(images) > 0
        report["splits"][split] = {
            "images": len(images),
            "ground_truth_mat": len(gts),
            "missing_ground_truth": missing_gt[:20],
            "missing_ground_truth_count": len(missing_gt),
            "orphan_ground_truth_count": len(orphan_gt),
            "ok": split_ok,
        }
        report["ok"] = report["ok"] and split_ok
        print(
            f"{split}: images={len(images)} mat={len(gts)} "
            f"missing_gt={len(missing_gt)} orphan_gt={len(orphan_gt)} ok={split_ok}"
        )
    out = Path("datasets/manifests/dataset_validation.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Manifest: {out} (overall ok={report['ok']})")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
