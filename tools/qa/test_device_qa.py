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
# Committed digits from the reported Pixel 7 puzzle; zero denotes an empty cell.
PIXEL_BOARD = [[0, 0, 7, 0, 3, 5, 0, 0, 0], [0, 0, 0, 2, 0, 6, 0, 0, 9], [0, 0, 0, 7, 0, 0, 2, 4, 5], [0, 8, 3, 0, 0, 7, 0, 0, 0], [5, 0, 9, 0, 0, 0, 0, 0, 3], [2, 0, 0, 0, 0, 0, 5, 1, 4], [6, 0, 0, 3, 0, 0, 0, 0, 7], [7, 0, 0, 9, 0, 0, 0, 0, 8], [4, 0, 0, 1, 0, 0, 6, 3, 0]]


def window(package=PKG, flags="LAYOUT_IN_SCREEN KEEP_SCREEN_ON", focus=True):
    return f"""WINDOW MANAGER WINDOWS\n  Window #0 Window{{abc u0 {package}/.MainActivity}}:\n    mAttrs={{fl={flags}\n       pfl=FIT_INSETS_CONTROLLED}}\n  Window #1 Window{{xyz u0 other.app/.Main}}:\n    mAttrs={{fl=KEEP_SCREEN_ON}}\n  mCurrentFocus={'Window{abc u0 '+package+'/.MainActivity}' if focus else 'Window{xyz u0 other.app/.Main}'}\n"""


def xml_tree(nodes, package=PKG):
    root = ET.Element("hierarchy")
    for index, (desc, text) in enumerate(nodes):
        x, y = (index % 9)*30, (index // 9)*30
        ET.SubElement(root, "node", {"package": package, "bounds": f"[{x},{y}][{x+29},{y+29}]", "content-desc": desc,
                                     "text": text, "clickable":"true", "enabled":"true"})
    return ET.tostring(root)


class FakeSudoku:
    def __init__(self):
        self.screen, self.notes, self.answer, self.mode, self.history = "title", set(), None, False, []
        self.taps = []
        self.conflict = False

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
            if self.conflict:
                items.append(("", "CONFLICT · puzzle"))
            items += [(f"Digit {i}", str(i)) for i in range(1, 10)]
            for r in range(1, 10):
                for c in range(1, 10):
                    value = ", candidates " + (", ".join(map(str, sorted(self.notes))) or "none") if self.answer is None else f", {self.answer}"
                    given = PIXEL_BOARD[r-1][c-1]
                    items.append((f"Row {r}, column {c}" + (value if (r,c)==(1,1) else f", {given}" if given else ", candidates none"), ""))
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
            digit = int(label[-1])
            if not self.mode and digit in {PIXEL_BOARD[r][c] for r in range(9) for c in range(9) if r == 0 or c == 0 or (r<3 and c<3)}:
                self.conflict = True
                return
            self.conflict = False
            self.history.append((self.notes.copy(), self.answer))
            if self.mode:
                self.notes.symmetric_difference_update({digit})
            else:
                self.notes.clear()
                self.answer = digit


class FakeRacer:
    package = q.PREFIX + "console"

    def __init__(self, initial="active", crash_on_pause=False, crash_after_swipe=True, never_recovers=False):
        self.state = initial
        self.crash_on_pause = crash_on_pause
        self.crash_after_swipe = crash_after_swipe
        self.never_recovers = never_recovers
        self.taps = []
        self.swipes = []

    def window(self):
        return window(self.package, flags="KEEP_SCREEN_ON" if self.state == "active" else "LAYOUT_IN_SCREEN")

    def screenshot(self):
        return FakeSudoku().screenshot()

    def tree(self, package):
        if self.state == "active":
            items = [("", "Pause"), ("Lua playfield", "")]
        elif self.state == "paused":
            items = [("", "Resume"), ("", "Quit to library")]
        elif self.state == "crash":
            items = [("Lua playfield", ""), ("", "Crash! 0.16 km"), ("", "Restart"), ("", "Library")]
        else:
            items = [("", "games")]
        raw = xml_tree(items, package)
        return raw, q.parse_tree(raw, package)

    def tap(self, node):
        label = node.desc or node.text
        self.taps.append(label)
        if label == "Pause":
            self.state = "crash" if self.crash_on_pause else "paused"
            self.crash_on_pause = False
        elif label == "Resume":
            self.state = "active"
        elif label == "Restart":
            self.state = "crash" if self.never_recovers else "active"
        elif label in ("Library", "Quit to library"):
            self.state = "library"
        else:
            raise AssertionError(label)

    def swipe(self, bounds):
        self.swipes.append(bounds)
        if self.crash_after_swipe:
            self.state = "crash"


class DeviceQA(unittest.TestCase):
    def test_flags_focus_and_format(self):
        self.assertTrue(q.keep_screen_flag(window(), PKG))
        self.assertFalse(q.keep_screen_flag(window(flags="LAYOUT_IN_SCREEN"), PKG))
        self.assertTrue(q.keep_screen_flag(window(flags="0x00000080"), PKG))
        self.assertFalse(q.keep_screen_flag(window(flags="0x00000100"), PKG))
        self.assertIsNone(q.keep_screen_flag(window(focus=False), PKG))
        self.assertIsNone(q.keep_screen_flag(window(flags="???"), PKG))

    def test_pixel_full_window_dump_and_exact_token(self):
        # The input-focus line is from the owner's Pixel 7. The window
        # attributes below are synthetic, not a captured device result.
        package = q.PREFIX + "blocks"
        focus = f"  mCurrentFocus=Window{{4044845 u0 {package}/org.sableos.games.MainActivity}}"
        narrow = f"""WINDOW MANAGER WINDOWS (dumpsys window windows)
  Window #0 Window{{xyz u0 other.app/.Main}}:
    mAttrs={{fl=KEEP_SCREEN_ON}}
  Window #1 Window{{4044845 u0 {package}/org.sableos.games.MainActivity}}:
    mAttrs={{(0,0)(fillxfill) sim={{adjust=resize}} ty=BASE_APPLICATION
      fl=LAYOUT_IN_SCREEN KEEP_SCREEN_ON
      pfl=FIT_INSETS_CONTROLLED}}
"""
        full = f"WINDOW MANAGER DISPLAY CONTENTS\n{focus}\n  mFocusedApp=ActivityRecord{{246040739 u0 {package}/org.sableos.games.MainActivity t471}}\n" + narrow
        self.assertIsNone(q.focus_token(narrow, package))
        self.assertEqual("4044845", q.focus_token(full, package))
        self.assertTrue(q.keep_screen_flag(full, package))
        self.assertFalse(q.keep_screen_flag(full.replace("LAYOUT_IN_SCREEN KEEP_SCREEN_ON", "LAYOUT_IN_SCREEN"), package))
        self.assertIsNone(q.focus_token(full, package + ".other"))
        adb = q.ADB("adb", "SERIAL")
        with patch.object(adb, "shell", return_value=full) as shell:
            self.assertEqual(full, adb.window())
            shell.assert_called_once_with("dumpsys", "window")

    def test_conflicting_or_missing_focus_fails_closed(self):
        base = window()
        same = f"  mCurrentFocus=Window{{abc u0 {PKG}/.MainActivity}}"
        self.assertEqual("abc", q.focus_token(base + same, PKG))
        for line in ("  mCurrentFocus=null", "  mCurrentFocus=Window{xy u0 com.android.systemui/.Dialog}",
                     f"  mCurrentFocus=Window{{new u0 {PKG}/.MainActivity}}", "  mCurrentFocus=unknown"):
            with self.subTest(line=line):
                self.assertIsNone(q.focus_token(base + line, PKG))
                self.assertIsNone(q.keep_screen_flag(base + line, PKG))
        stale = f"mFocusedApp=ActivityRecord{{abc u0 {PKG}/.MainActivity}}"
        self.assertIsNone(q.focus_token(stale, PKG))

    def test_only_focused_window_attributes_can_prove_flag(self):
        base = window()
        # A different window, a private flag or an unrelated field must
        # not substitute for an absent focused application LayoutParams.fl.
        missing = base.replace("mAttrs={fl=LAYOUT_IN_SCREEN KEEP_SCREEN_ON", "mAttrs={pfl=KEEP_SCREEN_ON")
        self.assertIsNone(q.keep_screen_flag(missing, PKG))
        no_attrs = base.replace("mAttrs={fl=LAYOUT_IN_SCREEN KEEP_SCREEN_ON", "mOther={fl=KEEP_SCREEN_ON")
        self.assertIsNone(q.keep_screen_flag(no_attrs, PKG))
        broken = base.replace("pfl=FIT_INSETS_CONTROLLED}", "pfl=FIT_INSETS_CONTROLLED")
        self.assertIsNone(q.keep_screen_flag(broken, PKG))
        wrong_package = base.replace(f"Window #0 Window{{abc u0 {PKG}", "Window #0 Window{abc u0 other.app")
        self.assertIsNone(q.keep_screen_flag(wrong_package, PKG))
        self.assertFalse(q.keep_screen_flag(window(flags="0"), PKG))
        self.assertFalse(q.keep_screen_flag(window(flags="LAYOUT_IN_SCREEN").replace("pfl=FIT_INSETS_CONTROLLED", "pfl=KEEP_SCREEN_ON"), PKG))

    def test_verify_staged_reuses_verified_receipt_without_install(self):
        class FakeADB:
            def __init__(self, executable, serial): pass
            def call(self, *args, **kwargs):
                if args == ("get-state",): return "device"
                if args[0] == "logcat": return ""
                raise AssertionError(f"Unexpected ADB call: {args}")
            def shell(self, *args, **kwargs):
                replies = {("getprop", "ro.product.model"): "Pixel 7",
                           ("getprop", "ro.build.version.sdk"): "36",
                           ("settings", "get", "system", "screen_off_timeout"): "30000",
                           ("settings", "get", "global", "stay_on_while_plugged_in"): "0",
                           ("date", "+%m-%dT%H:%M:%S"): "12-28T13:40:00",
                           ("dumpsys", "power"): "mWakefulness=Awake"}
                return replies[args]
            def window(self): return window()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/".sable-qa"; root.mkdir()
            staged = root/"apks"; staged.mkdir()
            commit = "1"*40
            (staged/"SOURCE_COMMIT.txt").write_text(commit+"\n")
            checks = []
            for flavor in q.FLAVORS:
                apk = staged/f"sable-{flavor}-1.0.1.apk"; apk.write_bytes(flavor.encode())
                checks.append(hashlib.sha256(apk.read_bytes()).hexdigest()+"  ./"+apk.name)
            (staged/"SHA256SUMS.txt").write_text("\n".join(checks))
            args = ["--serial", "SERIAL", "--verify-staged", "--allow-new-runs", "--only", "blocks"]
            with patch.object(q.qa, "WORKSPACE", root), patch.object(q, "ADB", FakeADB), \
                    patch.object(q.subprocess, "check_output", return_value=commit+"\n"), \
                    patch.object(q.Runner, "native", return_value="REVIEW: synthetic") as native:
                self.assertEqual(3, q.main(args))
                native.assert_called_once_with("blocks")
                evidence = json.loads((root/"actual"/"DEVICE.json").read_text())
                self.assertEqual(commit, evidence["commit"])
                self.assertEqual("verify-staged", evidence["apk_mode"])
                self.assertEqual(q.sha256(Path(q.__file__)), evidence["qa_runner_sha256"])
                # A missing focus record blocks preflight, before any scenario.
                (root/"actual").rename(root/"previous-actual")
                native.reset_mock()
                with patch.object(FakeADB, "window", return_value="mFocusedApp=stale"):
                    self.assertEqual(2, q.main(args))
                native.assert_not_called()
                detail = json.loads((root/"actual"/"results.json").read_text())["results"][0]
                self.assertEqual("preflight", detail["scenario"])
                self.assertIn("No unambiguous", detail["detail"])
                (root/"actual").rename(root/"blocked-actual")
                with patch.object(q.Runner, "lua", return_value="REVIEW: synthetic") as lua:
                    self.assertEqual(3, q.main(["--serial", "SERIAL", "--verify-staged", "--allow-new-runs",
                                              "--only", "console", "--lua-title", "Tilt Racer",
                                              "--lua-title", "Motion 2048", "--lua-title", "Tilt Racer"]))
                    self.assertEqual(["Tilt Racer", "Motion 2048"], [c.args[0] for c in lua.call_args_list])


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
            self.assertIn("sudoku-conflict-rejected.png", runner.results[0].evidence)
            answer = json.loads((Path(d)/"sudoku-answer-selection.json").read_text())
            self.assertEqual(1, answer["legal_digit"])
            self.assertEqual(2, answer["conflicting_digit"])
            self.assertEqual(1, json.loads((Path(d)/"results.json").read_text())["counts"]["PASS"])

    def test_sudoku_visible_board_chooses_conflict_free_digits(self):
        for shift in range(9):
            with self.subTest(shift=shift):
                items = []
                for r in range(9):
                    for c in range(9):
                        v = PIXEL_BOARD[r][c]
                        label = f"Row {r+1}, column {c+1}, " + (str((v-1+shift)%9+1) if v else "candidates none")
                        items.append((label, ""))
                board = q.sudoku_board(q.parse_tree(xml_tree(items), PKG))
                node, legal, conflict = q.sudoku_test_digits(board)
                self.assertTrue(node.desc.startswith("Row 1, column 1,"))
                peers = {(v-1+shift)%9+1 for r in range(9) for c in range(9)
                         if (r == 0 or c == 0 or (r<3 and c<3)) and (v:=PIXEL_BOARD[r][c])}
                self.assertNotIn(legal, peers)
                self.assertIn(conflict, peers)
        nodes = q.parse_tree(xml_tree(items), PKG)
        for invalid in (nodes[:-1], nodes + nodes[:1]):
            with self.assertRaises(q.Failed):
                q.sudoku_board(invalid)

    def test_tilt_racer_terminal_state_requires_complete_evidence(self):
        fake = FakeRacer(initial="crash")
        _, nodes = fake.tree(fake.package)
        self.assertEqual("crash", q.tilt_racer_state(nodes))
        for label in ("Restart", "Library", "Crash! 0.16 km", "Lua playfield"):
            with self.subTest(label=label), self.assertRaises(q.Failed):
                q.tilt_racer_state([n for n in nodes if not n.matches(label)])

    def test_tilt_racer_restarts_only_observed_crash_then_pauses(self):
        for initial, crash_on_pause, crash_after_swipe in (("crash", False, True), ("active", True, True), ("active", False, False)):
            with self.subTest(initial=initial, crash_on_pause=crash_on_pause), tempfile.TemporaryDirectory() as d, patch.object(q.time, "sleep"):
                fake = FakeRacer(initial, crash_on_pause, crash_after_swipe)
                runner = q.Runner(fake, Path(d), fresh=True)
                runner.package, runner.scenario = fake.package, "console-tilt-racer"
                bounds = runner.racer_pause_resume()
                fake.swipe(bounds)
                runner.racer_return()
                self.assertIn("Pause", fake.taps)
                self.assertIn("Resume", fake.taps)
                self.assertEqual("library", fake.state)
                self.assertEqual(int(initial == "crash" or crash_on_pause), fake.taps.count("Restart"))
                self.assertTrue(list(Path(d).glob("*window-race-*-paused.json")))
                self.assertTrue(list(Path(d).glob("*window-race-*-resumed.json")))
                self.assertFalse(json.loads((Path(d)/"console-tilt-racer-window-library-return.json").read_text())["keep_screen_on"])

    def test_tilt_racer_crash_only_cannot_pass_pause(self):
        with tempfile.TemporaryDirectory() as d, patch.object(q.time, "sleep"):
            fake = FakeRacer(initial="crash", never_recovers=True)
            runner = q.Runner(fake, Path(d), fresh=True)
            runner.package, runner.scenario = fake.package, "console-tilt-racer"
            with self.assertRaisesRegex(q.Failed, "all 3 attempts"):
                runner.racer_pause_resume()
            self.assertEqual(["Restart", "Restart"], fake.taps)
            self.assertFalse(list(Path(d).glob("*window-race-*-paused.json")))

    def test_tilt_racer_wrong_active_flag_is_failure_not_restart(self):
        class WrongFlag(FakeRacer):
            def window(self):
                return window(self.package, flags="LAYOUT_IN_SCREEN")
        with tempfile.TemporaryDirectory() as d, patch.object(q.time, "sleep"):
            fake = WrongFlag()
            runner = q.Runner(fake, Path(d), fresh=True)
            runner.package, runner.scenario = fake.package, "console-tilt-racer"
            with self.assertRaisesRegex(q.Failed, "KEEP_SCREEN_ON expected True"):
                runner.racer_pause_resume()
            self.assertEqual([], fake.taps)

    def test_idle_wait_uses_configured_timeout_and_checks_awake(self):
        class IdleFake(FakeSudoku):
            def shell(self, *args, **kwargs):
                if args == ("settings", "get", "system", "screen_off_timeout"):
                    return "60000"
                if args == ("settings", "get", "global", "stay_on_while_plugged_in"):
                    return "0"
                if args == ("dumpsys", "power"):
                    return "mWakefulness=Awake\nmStayOn=false"
                return super().shell(*args, **kwargs)
        with tempfile.TemporaryDirectory() as d, patch.object(q.time, "sleep") as sleep:
            fake = IdleFake()
            fake.screen = "play"
            runner = q.Runner(fake, Path(d), fresh=True, idle_check=True)
            runner.package, runner.scenario = PKG, "sudoku"
            runner.wait_actual_timeout()
            sleep.assert_any_call(65.0)
            self.assertTrue(json.loads((Path(d)/"sudoku-window-after-idle.json").read_text())["keep_screen_on"])

    def test_lua_title_requires_console(self):
        for args in ([], ["--only", "sudoku"]):
            with self.assertRaises(SystemExit) as cm:
                q.main(["--serial", "SERIAL", "--allow-new-runs", "--lua-title", "Tilt Racer"] + args)
            self.assertEqual(2, cm.exception.code)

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


class R4Gameplay(unittest.TestCase):
    def setUp(self):
        from PIL import Image, ImageDraw
        self.Image,self.Draw = Image,ImageDraw

    def png(self, image):
        dest=io.BytesIO();image.save(dest,format="PNG");return dest.getvalue()

    def test_bricks_paddle_and_ball_displacement(self):
        def frame(paddle, ball, y_offset):
            im=self.Image.new("RGB",(400,800),(8,10,20))
            d=self.Draw.Draw(im)
            d.rectangle((20,y_offset,379,y_offset+359),fill=(29,21,64))
            d.rectangle((paddle-20,y_offset+330,paddle+20,y_offset+340),fill=(47,208,181))
            d.ellipse((ball[0]-6,y_offset+ball[1]-6,ball[0]+6,y_offset+ball[1]+6),fill="white")
            return self.png(im)
        a=q.bricks_positions(frame(200,(200,315),180),(0,100,400,700))
        b=q.bricks_positions(frame(310,(310,315),180),(0,100,400,700))
        c=q.bricks_positions(frame(310,(310,210),230),(0,100,400,700))
        self.assertGreater(b[0]-a[0],.1)
        self.assertGreater(b[1]-c[1],.2)
        self.assertAlmostEqual(b[0],c[0],places=3)
        with self.assertRaises(q.Blocked):
            q.bricks_positions(self.png(self.Image.new("RGB",(400,800))),(0,100,400,700))

    def test_snake_detects_head_body_and_perpendicular_turn(self):
        def frame(y,body_y):
            im=self.Image.new("RGB",(400,800),(12,12,12));d=self.Draw.Draw(im)
            d.rectangle((20,200,379,559),fill=(16,48,31))
            d.rectangle((160,body_y,179,body_y+19),fill=(46,158,76))
            d.rectangle((190,y,209,y+19),fill=(139,224,78))
            return self.png(im)
        h,b,box=q.snake_positions(frame(330,330),(0,100,400,700))
        self.assertEqual((False,True),q.snake_turn(h,b))
        next_h,_,_=q.snake_positions(frame(380,350),(0,100,400,700))
        self.assertGreater(next_h[1]-h[1],.1)
        self.assertEqual((20,200,380,560),box)
        self.assertEqual((False,False),q.snake_turn((.6,.8),(.5,.8)))
        self.assertEqual((True,True),q.snake_turn((.75,.7),(.75,.6)))
        with self.assertRaises(q.Failed):q.snake_turn((.5,.5),(.5,.5))

    def snake_fixture(self, x, y, bx, by, top=200):
        im=self.Image.new("RGB",(400,800),(12,12,12));d=self.Draw.Draw(im)
        d.rectangle((20,top,379,top+359),fill=(16,48,31))
        d.rectangle((bx-9,by-9,bx+9,by+9),fill=(46,158,76))
        d.rectangle((x-9,y-9,x+9,y+9),fill=(139,224,78))
        return self.png(im)

    def snake_nodes(self, ended=True, paused=False):
        pkg=q.PREFIX+"snake"
        def n(label,bounds):
            return q.Node(label,"","",pkg,bounds,True,True)
        if paused:
            return [n("Resume",(90,300,310,345))]+([n("Play again",(90,350,310,395))] if ended else [])
        return [n("Game over · score · best 0",(10,50,300,80)),n("Game board",(0,100,400,700)),
                n("Pause",(335,40,395,90)),n("Play again",(100,710,300,770))]

    def test_snake_burst_order_and_cleanup(self):
        from unittest.mock import Mock
        adb=q.ADB("adb","serial")
        terminal=self.snake_nodes()
        again,pause=q.select(terminal,"Play again"),q.select(terminal,"Pause")
        frame=self.snake_fixture(230,390,205,390)
        remote="/data/local/tmp/sable-snake-Ab123Z"
        with patch.object(adb,"shell",side_effect=[remote,"","",""]) as shell,patch.object(adb,"call",
                 side_effect=[frame,frame,window(q.PREFIX+"snake")]) as call:
            self.assertEqual(frame,adb.snake_burst(again,pause,(20,200,380,560),False,False,180)[0])
            args=shell.call_args_list
            cmd=args[1].args[0]
            parts=["input tap 200 740","screencap -p "+remote+"/before.png","input swipe 200 470 200 290 100",
                   "sleep 0.180","screencap -p "+remote+"/after.png","dumpsys window","input tap 365 65"]
            self.assertEqual(sorted(cmd.index(part) for part in parts),[cmd.index(part) for part in parts])
            self.assertEqual(("rm","-f",remote+"/before.png",remote+"/after.png",remote+"/window.txt"),args[2].args)
            self.assertEqual(("rmdir",remote),args[3].args)
            self.assertEqual(3,call.call_count)
        with patch.object(adb,"shell",side_effect=[remote,q.Blocked("timeout"),"",""]) as shell:
            with self.assertRaisesRegex(q.Blocked,"timeout"):
                adb.snake_burst(again,pause,(20,200,380,560),False,False,180)
            self.assertEqual(("rmdir",remote),shell.call_args_list[-1].args)
        with patch.object(adb,"shell",return_value="/unexpected/path") as shell:
            with self.assertRaisesRegex(q.Blocked,"temporary path"):
                adb.snake_burst(again,pause,(20,200,380,560),False,False,180)
            self.assertEqual(1,shell.call_count)

    def snake_runner_fixture(self, root, *, ended=False, moved=True, active=True, focus=True, stale=False):
        from unittest.mock import Mock
        pkg=q.PREFIX+"snake"
        r=q.Runner(Mock(),root,True)
        r.package=pkg;r.scenario="snake"
        terminal=self.snake_fixture(368,391,343,391)
        before=terminal if stale else self.snake_fixture(230,391,205,391)
        # The actual R4 terminal UI shifted the board vertically after restart.
        # This test preserves a genuine board-relative direction measurement.
        after=self.snake_fixture(255,346 if moved else 391,230,391)
        r.wait_nodes=Mock(return_value=self.snake_nodes())
        r.tree=Mock(return_value=self.snake_nodes(ended=ended,paused=True))
        r.frame_bytes=Mock(return_value=terminal)
        r.foreground=Mock()
        r.capture=Mock()
        r.flag=Mock()
        r.adb.snake_burst.return_value=(before,after,window(pkg,flags="KEEP_SCREEN_ON" if active else "LAYOUT_IN_SCREEN",focus=focus))
        return r

    def test_snake_live_measures_turn_and_real_pause_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=self.snake_runner_fixture(Path(tmp))
            self.assertTrue(r.snake_live().startswith("REVIEW:"))
            r.adb.snake_burst.assert_called_once()
            self.assertEqual(100,json.loads((Path(tmp)/"snake-snake-1-turn-metrics.json").read_text())["swipe_ms"])
            r.flag.assert_any_call(False,"snake-1-paused")
            r.flag.assert_any_call(True,"snake-1-resumed")
            self.assertEqual("Resume",r.adb.tap.call_args.args[0].text)

    def test_snake_terminal_only_is_blocked_never_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=self.snake_runner_fixture(Path(tmp),ended=True,moved=False)
            with self.assertRaisesRegex(q.Blocked,"three timed attempts"):
                r.snake_live()
            self.assertEqual(3,r.adb.snake_burst.call_count)
            self.assertEqual(2,r.adb.tap.call_count)
            self.assertNotIn("snake-gameplay-metrics.json",[p.name for p in Path(tmp).iterdir()])

    def test_snake_live_no_turn_and_bad_flag_remain_failures(self):
        for kwargs,reason in (({"moved":False},"requested turn direction"),({"active":False},"KEEP_SCREEN_ON")):
            with self.subTest(kwargs=kwargs),tempfile.TemporaryDirectory() as tmp:
                r=self.snake_runner_fixture(Path(tmp),**kwargs)
                with self.assertRaisesRegex(q.Failed,reason):
                    r.snake_live()
                self.assertEqual(1,r.adb.snake_burst.call_count)
                r.adb.tap.assert_not_called()

    def test_snake_stale_terminal_frame_cannot_qualify_fresh_turn(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=self.snake_runner_fixture(Path(tmp),stale=True)
            with self.assertRaisesRegex(q.Blocked,"fresh head"):
                r.snake_live()
            r.adb.tap.assert_not_called()

    def test_snake_focus_and_restart_state_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=self.snake_runner_fixture(Path(tmp),focus=False)
            with self.assertRaisesRegex(q.Blocked,"focused active-window"):
                r.snake_live()
            r.adb.tap.assert_not_called()
        with tempfile.TemporaryDirectory() as tmp:
            r=self.snake_runner_fixture(Path(tmp))
            r.wait_nodes.return_value=[n for n in self.snake_nodes() if not n.text.startswith("Game over")]
            with self.assertRaisesRegex(q.Failed,"explicit game-over"):
                r.snake_live()
            r.adb.snake_burst.assert_not_called()

    def test_melons_arc_rejects_truncated_preview(self):
        def frame(last):
            im=self.Image.new("RGB",(500,240),(90,160,70));d=self.Draw.Draw(im)
            for x in range(60,last+1,25):
                y=60+int((x-250)**2/1400)
                d.ellipse((x-4,y-4,x+4,y+4),fill="white")
                d.ellipse((x-3,y-3,x+3,y+3),fill=(28,35,49))
            return self.png(im)
        marker=(440,90)
        out=q.melons_arc(frame(435),(0,0,500,240),marker)
        self.assertGreaterEqual(out["dots"],10)
        with self.assertRaisesRegex(q.Failed,"endpoint"):
            q.melons_arc(frame(260),(0,0,500,240),marker)

    def test_status_rejects_picker_and_ambiguous_values(self):
        pattern=r"(\d+\.\d+) km · \d+ CR · \d+ km/h · Stage \d+ · .+"
        def nodes(*labels): return q.parse_tree(xml_tree([("",x) for x in labels]),PKG)
        self.assertIsNone(q.status_match(nodes("Best 0.71 km · Garage"),pattern))
        self.assertEqual("0.12",q.status_match(nodes("0.12 km · 0 CR · 55 km/h · Stage 1 · City"),pattern).group(1))
        with self.assertRaises(q.Blocked):
            q.status_match(nodes("0.12 km · 0 CR · 55 km/h · Stage 1 · City",
                                 "0.13 km · 0 CR · 55 km/h · Stage 1 · City"),pattern)

    def test_render_delta_not_identical_frame(self):
        a=self.Image.new("RGB",(400,400),"black")
        b=a.copy();self.Draw.Draw(b).rectangle((0,0,199,199),fill="white")
        self.assertEqual(0,q.changed_pixels(self.png(a),self.png(a),(0,0,400,400)))
        self.assertAlmostEqual(.25,q.changed_pixels(self.png(a),self.png(b),(0,0,400,400)))

    def test_melons_level_cli_requires_flavor(self):
        for args in ([],["--only","sudoku"]):
            with self.assertRaises(SystemExit) as cm:
                q.main(["--serial","SERIAL","--allow-new-runs","--melons-level","1-2"]+args)
            self.assertEqual(2,cm.exception.code)

    def test_native_dispatch_preserves_targeted_paths(self):
        for flavor, method in (("bricks","bricks_live"),("gravelgears","gravel_live"),("gridrunner","gridrunner_live"),
                               ("tartarus","tartarus_live"),("snake","snake_live"),("melons","melons_live")):
            with self.subTest(flavor=flavor),tempfile.TemporaryDirectory() as tmp:
                r=q.Runner(None,Path(tmp),True)
                with patch.object(r,"enter_native") as enter,patch.object(r,"capture"),patch.object(r,method,return_value="REVIEW: fixture") as action:
                    self.assertEqual("REVIEW: fixture",r.native(flavor))
                    enter.assert_called_once_with(flavor)
                    action.assert_called_once_with()

    def test_wait_nodes_does_not_approve_selection_screen(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=q.Runner(None,Path(tmp),True)
            picker=q.parse_tree(xml_tree([("","Pick your rider"),("","Ride  (Enter)")]),PKG)
            with patch.object(r,"tree",return_value=picker) as tree,patch.object(q.time,"sleep"):
                with self.assertRaisesRegex(q.Failed,"live gameplay"):
                    r.wait_nodes("riding",lambda ns:q.select(ns,"Hop"))
                self.assertEqual(4,tree.call_count)


    def test_scripted_live_paths_execute_entry_actions_and_flags(self):
        from collections import deque
        from unittest.mock import Mock
        # Exercise real workflow code with captured-label/source-derived
        # statuses plus a simulated adapter. No connected phone is implied.
        def node_list(*labels):
            return q.parse_tree(xml_tree([("",x) for x in labels]),PKG)
        class ScriptRunner(q.Runner):
            def __init__(self, root, frames, sequences):
                super().__init__(Mock(), root, True)
                self.package=PKG;self.scenario="fixture"
                self.frames=deque(frames);self.sequences=deque(sequences)
                self.events=[]
                self.foreground=Mock()
                self.adb.screenshot.return_value=frames[0] if frames else b""
            def tree(self, tag):
                self.events.append(("tree",tag))
                return self.sequences.popleft()
            def frame_bytes(self, tag):
                self.events.append(("frame",tag))
                return self.frames.popleft()
            def click(self,label): self.events.append(("click",label))
            def flag(self,expected,label): self.events.append(("flag",expected,label))
            def pause_resume(self,flavor): self.events.append(("pause_resume",flavor))
            def target_tap(self,board,x,y): self.events.append(("target",x,y))
            def held_touch(self,node,ms=650): self.events.append(("hold",node.text,ms))
            def capture(self,tag): self.events.append(("capture",tag))
            def launch(self,flavor): self.events.append(("launch",flavor))
            def metrics(self,**values): self.events.append(("metrics",values))
        a=self.png(self.Image.new("RGB",(400,800),"black"))
        b=self.png(self.Image.new("RGB",(400,800),"white"))
        with tempfile.TemporaryDirectory() as tmp,patch.object(q.time,"sleep"):
            root=Path(tmp)
            # Ball launch and paddle measurement: synthetic known centroids,
            # while real bitmap extraction is covered independently above.
            r=ScriptRunner(root,[a,a,b],[node_list("0 · ♥♥♥ · 1-1 Wall","Launch","Game board")])
            field=self.Image.new("RGB",(120,120))
            with patch.object(q,"bricks_positions",side_effect=[(.5,.9),(.75,.9),(.75,.6)]),patch.object(q,"square_playfield",return_value=(field,(0,0,120,120))):
                self.assertTrue(r.bricks_live().startswith("REVIEW:"))
            self.assertIn(("click","Wall"),r.events)
            self.assertIn(("pause_resume","bricks"),r.events)
            r.adb.tap.assert_called_once()
            r=ScriptRunner(root,[a,b],[node_list("0  x1 · Day trail · gate 1","Hop","Pedal","Brake","Game board")])
            self.assertTrue(r.gravel_live().startswith("REVIEW:"))
            self.assertIn(("click","Ride  (Enter)"),r.events)
            self.assertIn(("hold","Pedal",650),r.events)
            r.adb.swipe.assert_called_once()
            r=ScriptRunner(root,[a,b],[node_list("Best 0.71 km · Garage","Game board"),
                           node_list("0.01 km · 0 CR · 55 km/h · Stage 1 · City","Surge","Game board"),
                           node_list("0.04 km · 0 CR · 75 km/h · Stage 1 · City")])
            self.assertTrue(r.gridrunner_live().startswith("REVIEW:"))
            self.assertIn(("target",.5,.8275),r.events)
            self.assertIn(("target",.75,.55),r.events)
            self.assertIn(("hold","Surge",650),r.events)
            r=ScriptRunner(root,[a,b],[node_list("100 HP · Asphodel · wave 1","Turn","Dash","Fire","Game board")])
            self.assertTrue(r.tartarus_live().startswith("REVIEW:"))
            self.assertIn(("click","GATE 01: ASPHODEL"),r.events)
            self.assertIn(("hold","Fire",650),r.events)
            # Explicit actual level header + aim change + path/end metrics.
            r=ScriptRunner(root,[a,b],[node_list("0 · 30° 70% · 1-2 Glass House · melons 3","Fire","Bitter Melons playfield"),
                                      node_list("0 · 30° 100% · 1-2 Glass House · melons 3","Fire","Bitter Melons playfield")])
            r.melons_level="1-2"
            r.adb.screenshot.return_value=self.png(self.Image.new("RGB",(800,400)))
            with patch.object(q,"melons_pixels",side_effect=[((100,100),.01),((180,120),.01)]),patch.object(q,"melons_arc",return_value={"dots":15}):
                self.assertTrue(r.melons_live().startswith("REVIEW: level 1-2"))
            self.assertIn(("pause_resume","melons"),r.events)
            # Console routes: actual Start, live clock progression, then actual
            # pause/resume plus library return instead of menu-only swipes.
            for name, first, later in (("Ball Maze","0 of 1 home · 1.2 s","0 of 1 home · 3.2 s"),
                                       ("Tilt Circuit","Lap 1/3 · 1.2 s · 3rd","Lap 1/3 · 3.2 s · 3rd · Off track")):
                r=ScriptRunner(root,[a,b],[node_list(name),node_list("Play"),node_list("Use touch"),
                    node_list(first,"Lua playfield"),node_list(later),node_list("games")])
                self.assertTrue(r.lua(name).startswith("REVIEW:"))
                self.assertIn(("click","Start"),r.events)
                self.assertIn(("flag",False,"library-return"),r.events)
                self.assertIn(("pause_resume","console"),r.events)
                if name=="Tilt Circuit": self.assertIn(("click","Easy"),r.events)


if __name__ == "__main__":
    unittest.main()
