"""Create reproducible train/val splits from paired images (copy, never move/delete).

Splitting unit is the source prefix (e.g. part_A/part_B) when present, so frames
from one recording never leak across splits; otherwise the filename stem.
The existing datasets/festival_crowd layout is already split — this utility is
for preparing NEW annotated material. Run with --dry-run to preview only.

Usage:
    python scripts/create_dataset_splits.py --images DIR --labels DIR --output DIR [--seed 42]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def split_key(name: str, seed: int) -> float:
    digest = hashlib.sha256(f"{seed}:{name}".encode()).hexdigest()
    return int(digest[:8], 16) / float(0xFFFFFFFF)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", required=True, help="directory of IMG_*.jpg images")
    parser.add_argument("--labels", required=True, help="matching GT_*.mat directory")
    parser.add_argument("--output", required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--val-fraction", type=float, default=0.2)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    img_dir, gt_dir = Path(args.images), Path(args.labels)
    pairs = []
    for img in sorted(img_dir.glob("*.jpg")):
        gt = gt_dir / f"GT_{img.stem}.mat"
        if gt.exists():
            pairs.append((img, gt))
    groups: dict[str, list[tuple[Path, Path]]] = {}
    for img, gt in pairs:
        prefix = img.stem.split("_")[0]
        group = prefix if prefix.startswith("part") else img.stem
        groups.setdefault(group, []).append((img, gt))

    manifest = {"seed": args.seed, "val_fraction": args.val_fraction, "splits": {}}
    for group, items in sorted(groups.items()):
        split = "val" if split_key(group, args.seed) < args.val_fraction else "train"
        manifest["splits"].setdefault(split, []).extend(p[0].name for p in items)
        if not args.dry_run:
            for img, gt in items:
                dest_img = Path(args.output) / split / "images" / img.name
                dest_gt = Path(args.output) / split / "ground_truth" / gt.name
                dest_img.parent.mkdir(parents=True, exist_ok=True)
                dest_gt.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(img, dest_img)
                shutil.copy2(gt, dest_gt)
    print(json.dumps({k: len(v) for k, v in manifest["splits"].items()}, indent=2))
    out = Path(args.output) / "split_manifest.json"
    if not args.dry_run:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(f"Manifest: {out}")
    else:
        print("Dry run — nothing copied.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
