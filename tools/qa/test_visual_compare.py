import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path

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
            baseline = root/"base.png"
            Image.new("RGB", (20,20), "white").save(baseline)
            Image.new("RGB", (20,20), "white").save(actual/"shot.png")
            manifest = root/"manifest.json"
            manifest.write_text(json.dumps({"approved_by":"owner", "device_model":"Pixel 7", "cases":[{"id":"crop", "reference":"base.png", "reference_sha256":hashlib.sha256(baseline.read_bytes()).hexdigest(), "actual":"shot.png", "crop":[0,0,20,20], "pixel_delta":8,"max_changed_fraction":0.01}]}))
            self.assertEqual(0,v.compare(manifest,actual,root/"pass"))
            Image.new("RGB", (20,20), "black").save(actual/"shot.png")
            self.assertEqual(1,v.compare(manifest,actual,root/"fail"))
            baseline.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                v.compare(manifest,actual,root/"tamper")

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
