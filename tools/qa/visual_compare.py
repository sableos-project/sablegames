#!/usr/bin/env python3
"""Compare explicitly approved stable crops; never create or update golden screenshots.

Requires Pillow in a local QA environment. Crop coordinates are native screenshot pixels.
All inputs and results are confined to the fixed local .sable-qa workspace.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

import qa_workspace as qa


def png_inventory(root: Path) -> dict[str, Path]:
    """Discover files in one real directory, without following links or descending."""
    return {entry.name: qa.file(entry) for entry in qa.directory(root).iterdir()
            if entry.suffix == ".png"}


def selected_png(inventory: dict[str, Path], name: str) -> Path:
    """Manifest strings are opaque lookup keys, not paths or existence probes."""
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*\.png", name):
        raise ValueError("Invalid approved PNG name")
    if name not in inventory:
        raise ValueError("PNG absent from the local QA inventory")
    return inventory[name]


def compare(baseline_dir: Path, actual_dir: Path, output: Path) -> int:
    from PIL import Image, ImageChops

    qa.directory(baseline_dir)
    qa.directory(actual_dir)
    config = json.loads(qa.file(baseline_dir / "manifest.json").read_text())
    if not config.get("approved_by") or not config.get("device_model") or not config.get("cases"):
        raise ValueError("Manifest must identify approving owner, device model and nonempty stable cases")
    device = json.loads(qa.file(actual_dir / "DEVICE.json").read_text())
    if device.get("model") != config["device_model"]:
        raise ValueError("Device model differs from approved baseline")
    references = png_inventory(baseline_dir)
    actuals = png_inventory(actual_dir)
    # Resolve no filename from JSON; look up only the existing, non-link PNG inventory.
    # A case ID is report metadata only, never used as a path.
    qa.fresh(output)
    results = []
    names = set()
    for index, case in enumerate(config["cases"], 1):
        name = case["id"]
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", name) or name in names:
            raise ValueError("Invalid/duplicate case id")
        names.add(name)
        reference = selected_png(references, case["reference"])
        actual = selected_png(actuals, case["actual"])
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
            diff_name = f"case-{index:03d}-diff.png"
            diff.save(output / diff_name)
            results.append({"id": name, "status": "PASS" if fraction <= tolerance else "FAIL", "changed_fraction": fraction, "max_changed_fraction": tolerance, "diff": diff_name})
    (output / "visual-results.json").write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results, indent=2))
    return 1 if any(x["status"] != "PASS" for x in results) else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)  # No filesystem parameters are accepted.
    try:
        root = qa.workspace()
        return compare(root / "baseline", root / "actual", root / "visual-results")
    except (ValueError, OSError, ImportError, KeyError, TypeError) as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
