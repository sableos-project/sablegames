#!/usr/bin/env python3
"""Compare explicitly approved stable crops; never create or update golden screenshots.
Requires Pillow in a local QA environment. Crop coordinates are native screenshot pixels.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path


def safe(root: Path, relative: str) -> Path:
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f"Unsafe path: {relative}")
    return path


def compare(manifest: Path, actual_dir: Path, output: Path) -> int:
    from PIL import Image, ImageChops

    config = json.loads(manifest.read_text())
    if not config.get("approved_by") or not config.get("device_model") or not config.get("cases"):
        raise ValueError("Manifest must identify approving owner, device model and nonempty stable cases")
    device = json.loads((actual_dir / "DEVICE.json").read_text())
    if device.get("model") != config["device_model"]:
        raise ValueError("Device model differs from approved baseline")
    if output.exists():
        raise ValueError("Output directory must not exist; no evidence is overwritten")
    output.mkdir(parents=True)
    results = []
    names = set()
    for case in config["cases"]:
        name = case["id"]
        if not name or Path(name).name != name or name in names:
            raise ValueError("Invalid/duplicate case id")
        names.add(name)
        reference = safe(manifest.parent, case["reference"])
        actual = safe(actual_dir, case["actual"])
        if hashlib.sha256(reference.read_bytes()).hexdigest() != case["reference_sha256"]:
            raise ValueError(f"Approved baseline hash changed: {name}")
        with Image.open(reference) as r, Image.open(actual) as a:
            if r.size != a.size:
                results.append({"id": name, "status": "FAIL", "reason": "resolution differs"})
                continue
            x1, y1, x2, y2 = case["crop"]
            if not (0 <= x1 < x2 <= r.width and 0 <= y1 < y2 <= r.height):
                raise ValueError(f"Invalid crop: {name}")
            pixel_delta = case["pixel_delta"]
            tolerance = case["max_changed_fraction"]
            if not (isinstance(pixel_delta, int) and 0 <= pixel_delta <= 32 and 0 <= tolerance <= 0.10):
                raise ValueError(f"Unbounded threshold: {name}")
            diff = ImageChops.difference(r.convert("RGB").crop((x1,y1,x2,y2)), a.convert("RGB").crop((x1,y1,x2,y2)))
            pixels = diff.get_flattened_data() if hasattr(diff, "get_flattened_data") else diff.getdata()
            changed = sum(max(pixel) > pixel_delta for pixel in pixels)
            fraction = changed / (diff.width * diff.height)
            diff.save(output / f"{name}-diff.png")
            results.append({"id": name, "status": "PASS" if fraction <= tolerance else "FAIL", "changed_fraction": fraction, "max_changed_fraction": tolerance})
    (output / "visual-results.json").write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results, indent=2))
    return 1 if any(x["status"] != "PASS" for x in results) else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--actual", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        return compare(args.manifest, args.actual, args.out)
    except (ValueError, OSError, ImportError, KeyError, TypeError) as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
