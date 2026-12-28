#!/usr/bin/env python3
"""Host-driven, non-root Sable Games physical QA. Python 3.10+, platform-tools only.

The runner never clears app data, uninstalls, changes device-wide settings, or signs APKs.
Interaction evidence is not treated as proof of unobservable game rules or physics.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import struct
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

import qa_workspace as qa

PREFIX = "org.sableos.games."
FLAVORS = ("blocks", "bricks", "cards", "console", "game2048", "gravelgears", "gridrunner", "installer", "ludo", "mahjong", "melons", "minesweeper", "reversi", "scaffold", "snake", "snakesladders", "solitaire", "sudoku", "tartarus", "words")
LUA_GAMES = ("Ball Maze", "Motion 2048", "Ramp Rush", "Sky Roll", "Sokoban Tilt", "Tilt Circuit", "Tilt Maze", "Tilt Racer")
# Purposeful initial touch actions; a screenshot alone is never a semantic win/score assertion.
ACTIONS = {
    "blocks": ("Left", "Hard drop"), "bricks": ("Launch",), "cards": ("Teen Patti",),
    "ludo": ("Roll",), "mahjong": ("Hint",), "minesweeper": ("Flag", "Reveal"),
    "snakesladders": ("Roll",), "solitaire": ("Turn",), "words": ("A",),
    "gravelgears": ("Play", "Start", "Hop"), "gridrunner": ("Start", "Race", "Surge"),
    "tartarus": ("Start", "Play", "Fire"), "scaffold": ("Jump",), "snake": ("Right",),
}


class Blocked(RuntimeError):
    """Environment/observability issue, not a proven application defect."""


class Failed(AssertionError):
    """An asserted outcome was observed and is incorrect."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise Failed(message)


def sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() if hasattr(hashlib, "file_digest") else _stream_hash(f)


def _stream_hash(f) -> str:
    digest = hashlib.sha256()
    for chunk in iter(lambda: f.read(1024 * 1024), b""):
        digest.update(chunk)
    return digest.hexdigest()


def parse_bounds(value: str) -> tuple[int, int, int, int]:
    m = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", value)
    if not m:
        raise Blocked(f"Invalid accessibility bounds: {value!r}")
    x1, y1, x2, y2 = map(int, m.groups())
    if x2 <= x1 or y2 <= y1:
        raise Blocked(f"Empty accessibility bounds: {value!r}")
    return x1, y1, x2, y2


def norm(value: str) -> str:
    return " ".join(value.casefold().split())


@dataclass(frozen=True)
class Node:
    text: str
    desc: str
    resource: str
    package: str
    bounds: tuple[int, int, int, int]
    clickable: bool
    enabled: bool

    @property
    def centre(self) -> tuple[int, int]:
        x1, y1, x2, y2 = self.bounds
        return (x1 + x2) // 2, (y1 + y2) // 2

    def matches(self, label: str) -> bool:
        return norm(label) in (norm(self.text), norm(self.desc), norm(self.resource))


def parse_tree(raw: bytes, package: str) -> list[Node]:
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise Blocked(f"Unreadable UI hierarchy: {exc}") from exc
    nodes = []
    for n in root.iter("node"):
        a = n.attrib
        if a.get("package") != package:
            continue
        try:
            bounds = parse_bounds(a.get("bounds", ""))
        except Blocked:
            continue
        nodes.append(Node(a.get("text", ""), a.get("content-desc", ""), a.get("resource-id", ""), package, bounds,
                          a.get("clickable") == "true", a.get("enabled") == "true"))
    if not nodes:
        raise Blocked(f"No accessibility nodes for focused package {package}")
    return nodes


def select(nodes: list[Node], label: str) -> Node | None:
    matches = [n for n in nodes if n.enabled and n.matches(label)]
    if not matches:
        # Merged Compose menu rows can expose the title followed by other text. Accept only
        # an exact leading label delimited by a line break/comma/middle dot; never substring match.
        lead = label.casefold()
        matches = [n for n in nodes if n.enabled and any(value.casefold().startswith(lead + sep)
                   for value in (n.text, n.desc) for sep in ("\n", ", ", " · "))]
    if not matches:
        return None
    clickable = [n for n in matches if n.clickable]
    matches = clickable or matches
    # Nested Compose text and its clickable parent often share bounds. Different targets are unsafe.
    if len({n.centre for n in matches}) != 1:
        raise Blocked(f"Ambiguous UI label {label!r}; refusing arbitrary tap")
    return matches[0]


def focus_token(dump: str, package: str) -> str | None:
    for line in dump.splitlines():
        if "mCurrentFocus=" not in line:
            continue
        m = re.search(r"Window\{([^\s}]+)\s+u\d+\s+([^\s}/]+)", line)
        if m and m.group(2) == package:
            return m.group(1)
    return None


def keep_screen_flag(dump: str, package: str) -> bool | None:
    token = focus_token(dump, package)
    if token is None:
        return None
    sections = re.split(r"(?m)^\s*Window #\d+ Window\{", dump)
    for section in sections[1:]:
        if section.split(None, 1)[0] != token:
            continue
        # Only the focused window's attributes (never another app or power-manager global state).
        m = re.search(r"(?m)\bfl=([^\n}]+)", section)
        if m:
            flags = re.split(r"\s+[a-z][A-Za-z0-9_]*=", m.group(1), maxsplit=1)[0].strip()
            if re.fullmatch(r"0x[\da-fA-F]+", flags):
                return bool(int(flags, 16) & 0x80)
            if re.fullmatch(r"[A-Z0-9_| ]+", flags):
                return "KEEP_SCREEN_ON" in re.split(r"[| ]+", flags)
            return None
        # Android formats LayoutParams flags as `fl=...` or a multiline `fl=...` string.
        return None
    return None


def png_size(data: bytes) -> tuple[int, int]:
    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR" or not data.endswith(b"IEND\xaeB`\x82"):
        raise Blocked("Invalid or incomplete adb screenshot")
    return struct.unpack(">II", data[16:24])


def melons_pixels(data: bytes, bounds: tuple[int, int, int, int]) -> tuple[tuple[float, float], float]:
    try:
        from PIL import Image
    except ImportError as exc:
        raise Blocked("Install Pillow in the local QA venv for Bitter Melons visual assertions") from exc
    with Image.open(io.BytesIO(data)) as image:
        x1,y1,x2,y2 = bounds
        if not (0 <= x1 < x2 <= image.width and 0 <= y1 < y2 <= image.height):
            raise Failed("Playfield bounds extend beyond screenshot")
        crop = image.convert("RGB").crop((x1,y1,x2,y2))
        pixels = crop.load()
        marker = [(x,y) for y in range(crop.height) for x in range(crop.width)
                  if all(abs(a-b) <= 4 for a,b in zip(pixels[x,y], (255,54,87)))]
        require(len(marker) >= 12, "No visible first-impact marker colour in aiming playfield")
        # A black/near-black right strip is not expected in World 1 daylight terrain.
        end = crop.width - max(4, crop.width//100)
        start = max(0, end - max(8, crop.width//25))
        y0, y1 = crop.height//10, crop.height*9//10
        dark = sum(max(pixels[x,y]) <= 35 for x in range(start,end) for y in range(y0,y1))
        fraction = dark / max(1,(end-start)*(y1-y0))
        require(fraction < 0.50, f"Wide-canvas right edge is {fraction:.0%} near-black (possible uncovered background)")
        return ((sum(x for x,_ in marker)/len(marker), sum(y for _,y in marker)/len(marker)), fraction)


class ADB:
    def __init__(self, executable: str, serial: str):
        self.executable = executable
        self.serial = serial

    def call(self, *args: str, timeout: float = 30, binary: bool = False) -> str | bytes:
        cmd = [self.executable, "-s", self.serial, *args]
        try:
            result = subprocess.run(cmd, capture_output=True, timeout=timeout, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise Blocked(f"adb {' '.join(args[:3])}: {exc}") from exc
        if result.returncode:
            raise Blocked(f"adb {' '.join(args[:3])}: {result.stderr.decode(errors='replace').strip()}")
        return result.stdout if binary else result.stdout.decode(errors="replace")

    def shell(self, *args: str, timeout: float = 30) -> str:
        return str(self.call("shell", *args, timeout=timeout))

    def window(self) -> str:
        return self.shell("dumpsys", "window", "windows")

    def tree(self, package: str) -> tuple[bytes, list[Node]]:
        # A unique remote temp file, removed even if reading/parsing fails; no shared-storage writes.
        name = f"/data/local/tmp/sable-ui-{time.time_ns()}.xml"
        try:
            reply = self.shell("uiautomator", "dump", "--compressed", name, timeout=18)
            if "ERROR" in reply.upper():
                raise Blocked(f"UI Automator: {reply.strip()}")
            raw = self.call("exec-out", "cat", name, binary=True)
            assert isinstance(raw, bytes)
            return raw, parse_tree(raw, package)
        finally:
            try:
                self.shell("rm", "-f", name)
            except Blocked:
                pass

    def tap(self, node: Node) -> None:
        self.shell("input", "tap", *map(str, node.centre))

    def key(self, key: str) -> None:
        self.shell("input", "keyevent", key)

    def swipe(self, bounds: tuple[int, int, int, int], horizontal: bool = True, reverse: bool = False) -> None:
        x1, y1, x2, y2 = bounds
        if horizontal:
            start = (x1 + (x2-x1)//4, (y1+y2)//2)
            end = (x1 + 3*(x2-x1)//4, (y1+y2)//2)
        else:
            start = ((x1+x2)//2, y1 + 3*(y2-y1)//4)
            end = ((x1+x2)//2, y1 + (y2-y1)//4)
        if reverse:
            start, end = end, start
        self.shell("input", "swipe", *map(str, (*start, *end, 450)))

    def screenshot(self) -> bytes:
        data = self.call("exec-out", "screencap", "-p", binary=True)
        assert isinstance(data, bytes)
        png_size(data)
        return data


@dataclass
class Result:
    scenario: str
    status: str
    detail: str
    evidence: list[str]


class Runner:
    def __init__(self, adb: ADB, out: Path, fresh: bool, idle_check: bool = False):
        self.adb, self.out, self.fresh, self.idle_check = adb, out, fresh, idle_check
        self.package = ""
        self.results: list[Result] = []
        self.evidence: list[str] = []
        self.scenario = ""

    def write(self, label: str, data: bytes, ext: str) -> Path:
        name = re.sub(r"[^a-zA-Z0-9_.-]", "_", f"{self.scenario}-{label}.{ext}")
        dest = self.out / name
        dest.write_bytes(data)
        if name not in self.evidence:
            self.evidence.append(name)
        return dest

    def tree(self, label: str = "tree") -> list[Node]:
        # Check package focus BEFORE reading/tapping; avoid interacting with system dialogs.
        self.foreground()
        raw, nodes = self.adb.tree(self.package)
        self.write(label, raw, "xml")
        return nodes

    def foreground(self) -> str:
        dump = self.adb.window()
        if focus_token(dump, self.package) is None:
            raise Blocked(f"Expected foreground window for {self.package}; unlock device / close dialogs")
        return dump

    def find(self, label: str, attempts: int = 2) -> Node:
        for i in range(attempts):
            nodes = self.tree(f"find-{label}-{i}")
            match = select(nodes, label)
            if match:
                return match
            time.sleep(0.4)
        raise Failed(f"Missing visible UI control: {label}")

    def click(self, label: str) -> None:
        self.adb.tap(self.find(label))
        time.sleep(0.4)

    def capture(self, label: str) -> Path:
        self.foreground()
        return self.write(label, self.adb.screenshot(), "png")

    def flag(self, expected: bool, label: str) -> None:
        # Give Compose and window attributes time to settle, including orientation changes.
        last = None
        for _ in range(5):
            time.sleep(0.35)
            dump = self.foreground()
            last = keep_screen_flag(dump, self.package)
            self.write(f"window-{label}", json.dumps({"package": self.package, "focused_token": focus_token(dump, self.package), "keep_screen_on": last}, indent=2).encode(), "json")
            if last is expected:
                return
        if last is None:
            raise Blocked("Focused window flags not readable on this Android build")
        raise Failed(f"KEEP_SCREEN_ON expected {expected}, observed {last} ({label})")

    def launch(self, flavor: str) -> None:
        self.package = PREFIX + flavor
        if self.fresh:
            self.adb.shell("am", "force-stop", self.package)
        clazz = "org.sableos.games.console.ConsoleActivity" if flavor == "console" else "org.sableos.games.MainActivity"
        reply = self.adb.shell("am", "start", "-W", "-n", f"{self.package}/{clazz}")
        self.write("launch", reply.encode(), "txt")
        if "Error" in reply or "Exception" in reply:
            raise Failed(f"Launch failed: {reply.strip()}")
        for _ in range(12):
            time.sleep(0.45)
            try:
                self.foreground()
                return
            except Blocked:
                continue
        raise Blocked(f"Unable to bring {self.package} to the foreground")

    def execute(self, scenario: str, action: Callable[[], str]) -> None:
        self.scenario, self.evidence = scenario, []
        try:
            detail = action()
            status = "REVIEW" if detail.startswith("REVIEW:") else "PASS"
        except Failed as exc:
            status, detail = "FAIL", str(exc)
        except Blocked as exc:
            status, detail = "BLOCKED", str(exc)
        except Exception as exc:  # unexpected host error must be visible and block qualification
            status, detail = "BLOCKED", f"Unexpected {type(exc).__name__}: {exc}"
        if status in ("FAIL", "BLOCKED"):
            try:
                self.capture("failure")
            except Blocked:
                pass
        self.results.append(Result(scenario, status, detail, list(self.evidence)))
        self.report()
        print(f"{status:7s} {scenario}: {detail}", flush=True)

    def report(self) -> None:
        records = [asdict(r) for r in self.results]
        counts = {k: sum(r.status == k for r in self.results) for k in ("PASS", "FAIL", "BLOCKED", "REVIEW")}
        (self.out / "results.json").write_text(json.dumps({"counts": counts, "results": records}, indent=2) + "\n")
        lines = ["# Sable Games physical QA", "", " | ".join(f"{k}: {v}" for k, v in counts.items()), "",
                 "| Scenario | Status | Detail |", "|---|---|---|"]
        lines += [f"| {r.scenario} | {r.status} | {r.detail.replace('|', '/').replace(chr(10), ' ')} |" for r in self.results]
        lines += ["", "PASS is limited to the explicit assertions in each scenario. REVIEW requires human assessment; BLOCKED/FAIL prevent qualification."]
        (self.out / "REPORT.md").write_text("\n".join(lines) + "\n")

    def enter_native(self, flavor: str) -> None:
        self.launch(flavor)
        self.capture("title")
        self.flag(False, "title")
        self.click("Pick a game" if flavor == "cards" else "Play")
        if flavor == "cards":
            self.click("Teen Patti")
        elif flavor == "melons":
            # Existing progress may open a later world. Do not reset that progress just to select World 1.
            level = select(self.tree("level-picker"), "1-1")
            if level is None:
                raise Blocked("World 1 level 1-1 not visible; owner must select World 1 without deleting progress")
            self.adb.tap(level)
            time.sleep(2.5)
        self.flag(True, "active")

    def wait_actual_timeout(self) -> None:
        raw = self.adb.shell("settings", "get", "system", "screen_off_timeout").strip()
        stay = self.adb.shell("settings", "get", "global", "stay_on_while_plugged_in").strip()
        if stay not in ("0", "null") or not raw.isdigit() or not 1000 <= int(raw) <= 120000:
            raise Blocked("Idle timeout test requires developer Stay awake off and configured screen timeout 1–120 seconds; no settings were changed")
        before = self.adb.shell("dumpsys", "power")
        self.write("power-before-idle", "\n".join(line for line in before.splitlines() if "mWakefulness=" in line or "mStayOn=" in line).encode(), "txt")
        require("mWakefulness=Awake" in before, "Screen not awake before idle test")
        if "mStayOn=true" in before:
            raise Blocked("System is holding display awake independently of the app")
        seconds = int(raw) / 1000 + 5
        print(f"Idle timeout check: no input for {seconds:.1f}s", flush=True)
        time.sleep(seconds)
        after = self.adb.shell("dumpsys", "power")
        self.write("power-after-idle", "\n".join(line for line in after.splitlines() if "mWakefulness=" in line or "mStayOn=" in line).encode(), "txt")
        require("mWakefulness=Awake" in after, "Screen did not remain awake beyond configured timeout")
        self.flag(True, "after-idle")

    def pause_resume(self, flavor: str) -> None:
        # Use the actual control first. When UI Automator cannot observe an animating tree,
        # use the app's documented key route and explicitly retain that fallback in evidence.
        try:
            self.click("Pause")
        except Blocked:
            self.foreground()
            self.adb.key("KEYCODE_BACK" if flavor in ("console", "scaffold") else "KEYCODE_MENU")
            self.write("pause-fallback", b"Hardware/system key route used because animated accessibility dump was unavailable.\n", "txt")
        self.flag(False, "paused")
        self.capture("paused")
        self.click("Resume")
        self.flag(True, "resumed")
        self.capture("resumed")

    def sudoku(self) -> str:
        self.enter_native("sudoku")
        nodes = self.tree("initial-controls")
        for label in ("Notes OFF", "Undo", "Erase", *(f"Digit {i}" for i in range(1, 10))):
            require(select(nodes, label) is not None, f"Sudoku's fixed control is missing: {label}")
        cells = [n for n in nodes if re.match(r"Row [1-9], column [1-9],", n.desc)]
        require(len({re.match(r"Row [1-9], column [1-9]", n.desc).group() for n in cells}) == 81, "Not all 81 Sudoku cells are visible")
        controls = [select(nodes, label) for label in ("Notes OFF", "Undo", "Erase", *(f"Digit {i}" for i in range(1, 10)))]
        width, height = png_size(self.adb.screenshot())
        require(height > width, "Pixel 7 Sudoku must be portrait")
        require(all(n and 0 <= n.bounds[0] < n.bounds[2] <= width and 0 <= n.bounds[1] < n.bounds[3] <= height for n in controls + cells), "Board or controls outside screenshot")
        require(len({n.centre for n in controls if n}) == 12, "Sudoku controls overlap or have duplicate centres")
        empty = next((n for n in cells if n.desc.endswith("candidates none")), None)
        require(empty is not None, "No empty Sudoku cell available")
        prefix = empty.desc.rsplit(", candidates", 1)[0]
        self.adb.tap(empty)
        self.click("Notes OFF")
        self.click("Digit 2")
        self.click("Digit 7")
        self.find(f"{prefix}, candidates 2, 7")
        self.capture("pencil-marks-two")
        self.click("Digit 2")
        self.find(f"{prefix}, candidates 7")
        self.click("Undo")
        self.find(f"{prefix}, candidates 2, 7")
        self.click("Erase")
        self.find(f"{prefix}, candidates none")
        self.click("Undo")
        self.find(f"{prefix}, candidates 2, 7")
        self.click("Notes ON")
        self.click("Digit 2")
        self.find(f"{prefix}, 2")
        self.click("Undo")
        self.find(f"{prefix}, candidates 2, 7")
        self.capture("pencil-undo")
        if self.idle_check:
            self.wait_actual_timeout()
        self.pause_resume("sudoku")
        return "81 cells; 12 fixed controls; candidate toggle, undo, erase, answer separation and pause window flags asserted"

    def native(self, flavor: str) -> str:
        if flavor == "sudoku":
            return self.sudoku()
        self.enter_native(flavor)
        self.capture("active")
        if flavor == "melons":
            width, height = png_size(self.adb.screenshot())
            require(width > height, "Pixel 7 Bitter Melons must be landscape")
            playfield = self.find("Bitter Melons playfield")
            first, dark0 = melons_pixels(self.adb.screenshot(), playfield.bounds)
            self.adb.swipe(playfield.bounds, horizontal=True)
            time.sleep(0.4)
            second, dark1 = melons_pixels(self.adb.screenshot(), playfield.bounds)
            require(abs(second[0]-first[0])+abs(second[1]-first[1]) >= 4, "Impact marker did not move after aim/power gesture")
            self.write("trajectory-pixels", json.dumps({"before": first, "after": second, "dark_edge_fractions": [dark0,dark1]}, indent=2).encode(), "json")
            self.capture("changed-aim")
        elif flavor in ("game2048", "reversi", "snake"):
            board = self.find("Game board")
            self.adb.swipe(board.bounds)
            self.capture("action")
        else:
            # Use one available, explicit game action rather than random taps. For selection screens
            # the initial action may enter a level; unobservable outcomes remain REVIEW.
            try:
                nodes = self.tree("controls")
                found = next((n for label in ACTIONS.get(flavor, ()) if (n := select(nodes, label))), None)
                if found:
                    self.adb.tap(found)
                    time.sleep(0.45)
                    self.capture("action")
            except Blocked:
                pass  # live canvas may not expose idle accessibility; pause assertion still must run.
        self.pause_resume(flavor)
        return ("REVIEW: active/paused/resumed screen-on flags, visible moving impact marker and wide-edge coverage asserted; first-impact physics and overall visual quality require review" if flavor == "melons" else "REVIEW: active/paused/resumed window flags asserted; available game-specific input and screenshots recorded; game-specific outcomes need review")

    def installer(self) -> str:
        self.launch("installer")
        self.capture("installer")
        # Never click Install, Remove, Add or any external links in the installer.
        self.tree("installer-ui")
        self.flag(False, "installer")
        return "Installer foreground and accessible UI verified; no downloads or install/remove actions performed"

    def lua(self, name: str) -> str:
        self.launch("console")
        self.flag(False, "library")
        # Library rows are lazily composed. Scroll only inside the Sable console, never on a system dialog.
        row = None
        for i in range(7):
            nodes = self.tree(f"library-{i}")
            row = select(nodes, name)
            if row:
                break
            width, height = png_size(self.adb.screenshot())
            self.adb.swipe((0, height // 4, width, height * 3 // 4), horizontal=False)
            time.sleep(0.35)
        if row is None:
            raise Failed(f"Bundled title not visible: {name}")
        self.adb.tap(row)
        time.sleep(0.5)
        nodes = self.tree("selected")
        play = select(nodes, "Play")
        if play:
            self.adb.tap(play)
            time.sleep(0.5)
        nodes = self.tree("before-start")
        touch = select(nodes, "Use touch")
        if touch:
            self.adb.tap(touch)
            time.sleep(0.5)
        self.flag(True, "active")
        self.capture("active")
        # In touch fallback the canvas exposes its actual bounds; gesture feeds the same game path.
        playfield = self.find("Lua playfield")
        self.adb.swipe(playfield.bounds)
        self.capture("swipe")
        if self.idle_check and name == "Motion 2048":
            self.wait_actual_timeout()
        self.pause_resume("console")
        # Back from active Console session pauses; Back from paused returns to the library.
        self.adb.key("KEYCODE_BACK")
        time.sleep(0.5)
        self.flag(False, "paused-again")
        self.adb.key("KEYCODE_BACK")
        time.sleep(0.5)
        self.flag(False, "library-return")
        return "REVIEW: bundled title opened; swipe dispatched; active/pause/resume/library window flags asserted; sensor, actual game mechanics and visuals remain review items"


def validate_apks(directory: Path, version: str, expected_commit: str) -> dict[str, Path]:
    qa.directory(directory)
    if qa.file(directory / "SOURCE_COMMIT.txt").read_text().strip() != expected_commit:
        raise Blocked("Signed APKs are not from current local commit")
    records = {}
    for line in qa.file(directory / "SHA256SUMS.txt").read_text().splitlines():
        m = re.fullmatch(r"([0-9a-fA-F]{64})\s+\*?(?:\./)?([^/]+\.apk)", line)
        if not m or m.group(2) in records:
            raise Blocked("Unreadable or duplicate APK checksum record")
        records[m.group(2)] = m.group(1).lower()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise Blocked("Expected a numeric release version (x.y.z)")
    # Version and receipt fields are names for equality checks, never paths.
    # Every actual Path is obtained from the fixed, local APK directory.
    expected_names = {f: f"sable-{f}-{version}.apk" for f in FLAVORS}
    if set(records) != set(expected_names.values()):
        raise Blocked("Signed APK checksum inventory is not the expected 20 flavors")
    staged = {entry.name: qa.file(entry) for entry in directory.iterdir()
              if entry.suffix == ".apk"}
    if set(staged) != set(expected_names.values()):
        raise Blocked("Staged APK inventory is not the expected 20 flavors")
    expected = {flavor: staged[name] for flavor, name in expected_names.items()}
    for path in expected.values():
        if sha256(path) != records[path.name]:
            raise Blocked(f"Checksum mismatch: {path.name}")
    return expected


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--only", choices=FLAVORS, action="append", help="repeat to select flavors; default all")
    parser.add_argument("--install-staged", action="store_true", help="install verified APKs from .sable-qa/apks")
    parser.add_argument("--version", default="1.0.1")
    parser.add_argument("--allow-new-runs", action="store_true", help="required; starts game sessions/puzzles and may alter local scores")
    parser.add_argument("--idle-check", action="store_true", help="wait configured timeout + 5s during Sudoku and Motion 2048; never change system settings")
    parser.add_argument("--fresh-session", action="store_true", help="force-stop each target before launch; unsaved current runs may be lost")
    args = parser.parse_args(argv)
    if not args.allow_new_runs:
        parser.error("explicit --allow-new-runs required (test interactions can alter progress; no data is cleared)")
    # No filesystem paths or executable locations come from command-line arguments.
    adb = ADB("adb", args.serial)
    try:
        root = qa.workspace()
        out = qa.fresh(root / "actual")
    except (OSError, ValueError) as exc:
        print(f"BLOCKED: cannot create a fresh .sable-qa/actual: {exc}", file=sys.stderr)
        return 2
    runner = Runner(adb, out, args.fresh_session, args.idle_check)
    try:
        require(adb.call("get-state").strip() == "device", "Selected serial is not connected/authorized")
        model = adb.shell("getprop", "ro.product.model").strip()
        api = adb.shell("getprop", "ro.build.version.sdk").strip()
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=qa.REPO_ROOT, text=True).strip()
        (out / "DEVICE.json").write_text(json.dumps({"model": model, "api": api, "commit": commit, "serial": args.serial,
            "screen_timeout_ms": adb.shell("settings", "get", "system", "screen_off_timeout").strip(),
            "stay_on_while_plugged_in": adb.shell("settings", "get", "global", "stay_on_while_plugged_in").strip()}, indent=2) + "\n")
        started = adb.shell("date", "+%m-%dT%H:%M:%S").strip().replace("T", " ") + ".000"
        if not re.fullmatch(r"\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.000", started):
            raise Blocked("Cannot establish device logcat time boundary")
        selected = tuple(dict.fromkeys(args.only or FLAVORS))
        if args.install_staged:
            apks = validate_apks(root / "apks", args.version, commit)
            for flavor in selected:
                reply = adb.call("install", "-r", str(apks[flavor]), timeout=120)
                require("Success" in reply, f"Install did not succeed for {flavor}: {reply}")
                print(f"Installed {apks[flavor].name}", flush=True)
        for flavor in selected:
            if flavor == "console":
                for name in LUA_GAMES:
                    runner.execute("console-" + name.lower().replace(" ", "-"), lambda n=name: runner.lua(n))
            elif flavor == "installer":
                runner.execute("installer", runner.installer)
            else:
                runner.execute(flavor, lambda f=flavor: runner.native(f))
        def process_health() -> str:
            relevant = []
            for buffer_name, filter_args in (("crash", ()), ("events", ("-s", "am_anr:I"))):
                logs = adb.call("logcat", "-d", "-b", buffer_name, "-T", started, *filter_args, timeout=30)
                relevant.extend(line for line in str(logs).splitlines() if PREFIX in line)
            runner.write("sable-only", ("\n".join(relevant) + "\n").encode(), "txt")
            require(not relevant, "New crash/ANR log lines for Sable package(s); inspect evidence")
            return "No Sable package lines in crash/ANR buffers since device run start"
        runner.execute("process-health", process_health)
    except (Failed, Blocked, OSError, ValueError, subprocess.SubprocessError) as exc:
        runner.results.append(Result("preflight", "BLOCKED", str(exc), []))
        runner.report()
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(f"Evidence: {out}")
    return 2 if any(r.status in ("FAIL", "BLOCKED") for r in runner.results) else (3 if any(r.status == "REVIEW" for r in runner.results) else 0)


if __name__ == "__main__":
    sys.exit(main())
