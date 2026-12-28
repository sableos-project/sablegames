from __future__ import annotations

import hashlib
import io
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

import device_qa as q

PKG = q.PREFIX + "sudoku"


def window(package=PKG, flags="LAYOUT_IN_SCREEN KEEP_SCREEN_ON", focus=True):
    return f"""WINDOW MANAGER WINDOWS\n  Window #0 Window{{abc u0 {package}/.MainActivity}}:\n    mAttrs={{fl={flags}\n       pfl=FIT_INSETS_CONTROLLED}}\n  Window #1 Window{{xyz u0 other.app/.Main}}:\n    mAttrs={{fl=KEEP_SCREEN_ON}}\n  mCurrentFocus={'Window{abc u0 '+package+'/.MainActivity}' if focus else 'Window{xyz u0 other.app/.Main}'}\n"""


def xml_tree(nodes):
    root = ET.Element("hierarchy")
    for index, (desc, text) in enumerate(nodes):
        x, y = (index % 9)*30, (index // 9)*30
        ET.SubElement(root, "node", {"package": PKG, "bounds": f"[{x},{y}][{x+29},{y+29}]", "content-desc": desc,
                                     "text": text, "clickable":"true", "enabled":"true"})
    return ET.tostring(root)


class FakeSudoku:
    def __init__(self):
        self.screen, self.notes, self.answer, self.mode, self.history = "title", set(), None, False, []
        self.taps = []

    def shell(self, *args, **kwargs):
        if args[:2] == ("am", "start"):
            self.screen = "title"
            return "Status: ok"
        if args[:2] == ("am", "force-stop"):
            return ""
        raise AssertionError(args)

    def window(self):
        return window(flags="KEEP_SCREEN_ON" if self.screen == "play" else "LAYOUT_IN_SCREEN")

    def screenshot(self):
        # PNG structure accepted by the screenshot parser; real comparison uses Pillow.
        import struct
        return b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + struct.pack(">II", 400, 800) + b"123456789" + b"IEND\xaeB`\x82"

    def tree(self, package):
        if self.screen == "title":
            items = [("", "Play")]
        elif self.screen == "pause":
            items = [("", "Resume")]
        else:
            items = [("", "Pause"), ("", "Notes ON" if self.mode else "Notes OFF"), ("", "Undo"), ("", "Erase")]
            items += [(f"Digit {i}", str(i)) for i in range(1, 10)]
            for r in range(1, 10):
                for c in range(1, 10):
                    value = ", candidates " + (", ".join(map(str, sorted(self.notes))) or "none") if self.answer is None else f", {self.answer}"
                    items.append((f"Row {r}, column {c}" + (value if (r,c)==(1,1) else ", 9"), ""))
        data = xml_tree(items)
        return data, q.parse_tree(data, package)

    def tap(self, node):
        label = node.desc or node.text
        self.taps.append(label)
        if label in ("Play", "Resume"):
            self.screen = "play"
        elif label == "Pause":
            self.screen = "pause"
        elif label.startswith("Notes "):
            self.mode = not self.mode
        elif label == "Undo":
            self.notes, self.answer = self.history.pop()
        elif label == "Erase":
            self.history.append((self.notes.copy(), self.answer))
            self.notes.clear()
            self.answer = None
        elif label.startswith("Digit "):
            self.history.append((self.notes.copy(), self.answer))
            digit = int(label[-1])
            if self.mode:
                self.notes.symmetric_difference_update({digit})
            else:
                self.notes.clear()
                self.answer = digit


class DeviceQA(unittest.TestCase):
    def test_flags_focus_and_format(self):
        self.assertTrue(q.keep_screen_flag(window(), PKG))
        self.assertFalse(q.keep_screen_flag(window(flags="LAYOUT_IN_SCREEN"), PKG))
        self.assertTrue(q.keep_screen_flag(window(flags="0x00000080"), PKG))
        self.assertFalse(q.keep_screen_flag(window(flags="0x00000100"), PKG))
        self.assertIsNone(q.keep_screen_flag(window(focus=False), PKG))
        self.assertIsNone(q.keep_screen_flag(window(flags="???"), PKG))

    def test_exact_bounds_and_ambiguity(self):
        nodes = q.parse_tree(xml_tree([("", "Play"), ("", "Play")]), PKG)
        with self.assertRaises(q.Blocked):
            q.select(nodes, "play")
        self.assertIsNone(q.select(nodes, "Play again"))
        with self.assertRaises(q.Blocked):
            q.parse_bounds("[10,10][10,10]")
        with self.assertRaises(q.Blocked):
            q.parse_tree(xml_tree([("", "Play")]), "other.package")

    def test_full_sudoku_interaction_flow(self):
        with tempfile.TemporaryDirectory() as d, patch.object(q.time, "sleep"):
            fake = FakeSudoku()
            runner = q.Runner(fake, Path(d), fresh=True)
            runner.execute("sudoku", runner.sudoku)
            self.assertEqual("PASS", runner.results[0].status, runner.results[0].detail)
            self.assertEqual({2,7}, fake.notes)
            self.assertIsNone(fake.answer)
            self.assertIn("Pause", fake.taps)
            self.assertIn("Resume", fake.taps)
            self.assertIn("sudoku-pencil-marks-two.png", runner.results[0].evidence)
            self.assertEqual(1, json.loads((Path(d)/"results.json").read_text())["counts"]["PASS"])

    def test_missing_notes_is_failure(self):
        class MissingNotes(FakeSudoku):
            def tree(self, package):
                raw, _ = super().tree(package)
                root = ET.fromstring(raw)
                for node in list(root):
                    if node.attrib.get("text", "").startswith("Notes "):
                        root.remove(node)
                data = ET.tostring(root)
                return data, q.parse_tree(data, package)
        with tempfile.TemporaryDirectory() as d, patch.object(q.time, "sleep"):
            runner = q.Runner(MissingNotes(), Path(d), fresh=False)
            runner.execute("sudoku", runner.sudoku)
            self.assertEqual("FAIL", runner.results[0].status)

    def test_receipt_tamper_blocks(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root/"SOURCE_COMMIT.txt").write_text("abc\n")
            lines=[]
            for f in q.FLAVORS:
                p=root/f"sable-{f}-1.0.1.apk"
                p.write_bytes(f.encode())
                lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  ./{p.name}")
            (root/"SHA256SUMS.txt").write_text("\n".join(lines))
            self.assertEqual(20, len(q.validate_apks(root,"1.0.1","abc")))
            with self.assertRaises(q.Blocked):
                q.validate_apks(root,"1.0.1","wrong")
            (root/"sable-blocks-1.0.1.apk").write_bytes(b"tampered")
            with self.assertRaises(q.Blocked):
                q.validate_apks(root,"1.0.1","abc")

    def test_apk_receipt_and_stage_symlinks_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage = root/"stage"; stage.mkdir()
            outside = root/"outside.txt"; outside.write_text("abc")
            (stage/"SOURCE_COMMIT.txt").symlink_to(outside)
            with self.assertRaises(ValueError):
                q.validate_apks(stage, "1.0.1", "abc")
            link = root/"linked-stage"; link.symlink_to(stage, target_is_directory=True)
            with self.assertRaises(ValueError):
                q.validate_apks(link, "1.0.1", "abc")

    def test_apk_inventory_rejects_extra_link_and_version_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"SOURCE_COMMIT.txt").write_text("abc\n")
            lines = []
            for flavor in q.FLAVORS:
                p = root/f"sable-{flavor}-1.0.1.apk"
                p.write_bytes(flavor.encode())
                lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  ./{p.name}")
            (root/"SHA256SUMS.txt").write_text("\n".join(lines))
            with self.assertRaises(q.Blocked):
                q.validate_apks(root, "../other", "abc")
            (root/"unexpected.apk").write_bytes(b"extra")
            with self.assertRaises(q.Blocked):
                q.validate_apks(root, "1.0.1", "abc")
            (root/"unexpected.apk").unlink()
            p = root/"sable-blocks-1.0.1.apk"
            outside = root/"same-content"; p.rename(outside); p.symlink_to(outside)
            with self.assertRaises(ValueError):
                q.validate_apks(root, "1.0.1", "abc")

    def test_device_cli_refuses_arbitrary_paths(self):
        with patch.object(q.qa, "workspace") as workspace:
            for argument in ("--apk-dir", "--out", "--adb"):
                with self.subTest(argument=argument), self.assertRaises(SystemExit) as cm:
                    q.main(["--serial", "SERIAL", "--allow-new-runs", argument, "/outside"])
                self.assertEqual(2, cm.exception.code)
            workspace.assert_not_called()

    def test_workspace_refuses_symlinks_and_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            workspace = root/".sable-qa"
            outside = root/"outside"; outside.mkdir()
            with patch.object(q.qa, "WORKSPACE", workspace):
                workspace.symlink_to(outside, target_is_directory=True)
                with self.assertRaises(ValueError):
                    q.qa.workspace()
                workspace.unlink()
                self.assertEqual(workspace, q.qa.workspace())
                actual = workspace/"actual"
                actual.symlink_to(outside, target_is_directory=True)
                with self.assertRaises(FileExistsError):
                    q.qa.fresh(actual)
                self.assertEqual([], list(outside.iterdir()))
                actual.unlink()
                self.assertEqual(actual, q.qa.fresh(actual))
                marker = actual/"marker.txt"; marker.write_text("preserve")
                with self.assertRaises(FileExistsError):
                    q.qa.fresh(actual)
                self.assertEqual("preserve", marker.read_text())

    def test_device_cli_fixed_paths_preflight(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/".sable-qa"
            class Disconnected:
                def __init__(self, executable, serial):
                    self.executable, self.serial = executable, serial
                def call(self, *args, **kwargs):
                    return "offline"
            with patch.object(q.qa, "WORKSPACE", root), patch.object(q, "ADB", Disconnected):
                self.assertEqual(2, q.main(["--serial", "SERIAL", "--allow-new-runs"]))
                saved = root/"actual"/"results.json"
                receipt = saved.read_bytes()
                self.assertEqual("BLOCKED", json.loads(receipt)["results"][0]["status"])
                self.assertEqual(2, q.main(["--serial", "SERIAL", "--allow-new-runs"]))
                self.assertEqual(receipt, saved.read_bytes())

    def test_review_not_pass(self):
        with tempfile.TemporaryDirectory() as d:
            runner=q.Runner(FakeSudoku(),Path(d),False)
            runner.execute("visual",lambda:"REVIEW: screenshot only")
            self.assertEqual("REVIEW", runner.results[0].status)
            self.assertEqual(0, json.loads((Path(d)/"results.json").read_text())["counts"]["PASS"])


if __name__ == "__main__":
    unittest.main()
