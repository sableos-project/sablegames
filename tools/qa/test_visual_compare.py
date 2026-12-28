import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import device_qa as q
import visual_compare as v

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = None


@unittest.skipIf(Image is None, "Pillow unavailable (required for visual checks)")
class VisualQA(unittest.TestCase):
    def test_baseline_pass_fail_and_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            actual = root/"actual"; actual.mkdir()
            (actual/"DEVICE.json").write_text(json.dumps({"model":"Pixel 7"}))
            baseline_dir = root/"baseline"; baseline_dir.mkdir()
            baseline = baseline_dir/"base.png"
            Image.new("RGB", (20,20), "white").save(baseline)
            Image.new("RGB", (20,20), "white").save(actual/"shot.png")
            manifest = baseline_dir/"manifest.json"
            manifest.write_text(json.dumps({"approved_by":"owner", "device_model":"Pixel 7", "cases":[{"id":"crop", "reference":"base.png", "reference_sha256":hashlib.sha256(baseline.read_bytes()).hexdigest(), "actual":"shot.png", "crop":[0,0,20,20], "pixel_delta":8,"max_changed_fraction":0.01}]}))
            self.assertEqual(0,v.compare(baseline_dir,actual,root/"pass"))
            Image.new("RGB", (20,20), "black").save(actual/"shot.png")
            self.assertEqual(1,v.compare(baseline_dir,actual,root/"fail"))
            baseline.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                v.compare(baseline_dir,actual,root/"tamper")

    def test_manifest_names_cannot_escape_or_be_used_as_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Real outside PNG; the attempted path must be rejected without opening it.
            Image.new("RGB", (2,2)).save(root/"outside.png")
            inputs = root/"baseline"; inputs.mkdir()
            Image.new("RGB", (2,2)).save(inputs/"approved.png")
            inventory = v.png_inventory(inputs)
            self.assertEqual(inputs/"approved.png", v.selected_png(inventory, "approved.png"))
            for value in ("../outside.png", str(root/"outside.png"), "dir/approved.png",
                          "dir\\approved.png", "./approved.png", "missing.png", "approved.png/../outside.png"):
                with self.subTest(value=value), self.assertRaises(ValueError):
                    v.selected_png(inventory, value)

    def test_symlinked_screenshot_and_manifest_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inputs = root/"baseline"; inputs.mkdir()
            actual = root/"actual"; actual.mkdir()
            outside = root/"outside.png"
            Image.new("RGB", (2,2)).save(outside)
            (inputs/"linked.png").symlink_to(outside)
            with self.assertRaises(ValueError):
                v.png_inventory(inputs)
            (inputs/"linked.png").unlink()
            (inputs/"manifest.json").symlink_to(outside)
            with self.assertRaises(ValueError):
                v.compare(inputs, actual, root/"result")
            self.assertFalse((root/"result").exists())

    def test_visual_cli_refuses_arbitrary_paths(self):
        with patch.object(v.qa, "workspace") as workspace:
            for argument in ("--manifest", "--actual", "--out"):
                with self.subTest(argument=argument), self.assertRaises(SystemExit) as cm:
                    v.main([argument, "/outside"])
                self.assertEqual(2, cm.exception.code)
            workspace.assert_not_called()

    def test_fixed_workspace_cli_compares_and_preserves_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/".sable-qa"; root.mkdir()
            baseline = root/"baseline"; baseline.mkdir()
            actual = root/"actual"; actual.mkdir()
            (actual/"DEVICE.json").write_text(json.dumps({"model":"Pixel 7"}))
            Image.new("RGB", (3,3), "white").save(baseline/"base.png")
            Image.new("RGB", (3,3), "white").save(actual/"shot.png")
            manifest = baseline/"manifest.json"
            config = {"approved_by":"owner", "device_model":"Pixel 7", "cases":[{
                "id":"crop", "reference":"base.png",
                "reference_sha256":hashlib.sha256((baseline/"base.png").read_bytes()).hexdigest(),
                "actual":"shot.png", "crop":[0,0,3,3], "pixel_delta":8, "max_changed_fraction":0.01}]}
            manifest.write_text(json.dumps(config))
            with patch.object(v.qa, "WORKSPACE", root):
                self.assertEqual(0, v.main([]))
                output = root/"visual-results"
                result = json.loads((output/"visual-results.json").read_text())
                self.assertEqual("case-001-diff.png", result[0]["diff"])
                self.assertTrue((output/result[0]["diff"]).is_file())
                old = (output/"visual-results.json").read_bytes()
                self.assertEqual(2, v.main([]))
                self.assertEqual(old, (output/"visual-results.json").read_bytes())
            # Case IDs cannot name output paths even when references are legitimate.
            config["cases"][0]["id"] = "../escape"
            manifest.write_text(json.dumps(config))
            with self.assertRaises(ValueError):
                v.compare(baseline, actual, root/"other-results")
            self.assertFalse((root/"escape-diff.png").exists())

    def test_melons_marker_gap_detection(self):
        image = Image.new("RGB", (300,100), "skyblue")
        draw = ImageDraw.Draw(image)
        draw.line((100,40,120,40), fill=(255,54,87), width=3)
        draw.line((110,30,110,50), fill=(255,54,87), width=3)
        data=io.BytesIO();image.save(data,format="PNG")
        centre, dark=q.melons_pixels(data.getvalue(),(0,0,300,100))
        self.assertAlmostEqual(110,centre[0]);self.assertEqual(0,dark)
        draw.rectangle((280,0,299,99),fill="black")
        data=io.BytesIO();image.save(data,format="PNG")
        with self.assertRaises(q.Failed):
            q.melons_pixels(data.getvalue(),(0,0,300,100))


if __name__ == "__main__":
    unittest.main()
