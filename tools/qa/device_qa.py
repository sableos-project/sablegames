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


def sudoku_board(nodes: list[Node]) -> dict[tuple[int, int], tuple[Node, int | None]]:
    """Read the observed puzzle, not a fixed or predicted random seed."""
    board = {}
    for node in nodes:
        if not node.desc.startswith("Row "):
            continue
        match = re.fullmatch(r"Row ([1-9]), column ([1-9]), (?:([1-9])|candidates (?:none|[1-9](?:, [1-9])*))", node.desc)
        require(match is not None, f"Unrecognized Sudoku cell semantics: {node.desc}")
        r, c, digit = match.groups()
        coordinate = (int(r), int(c))
        require(coordinate not in board, f"Duplicate Sudoku cell: {coordinate}")
        board[coordinate] = (node, int(digit) if digit else None)
    require(len(board) == 81, "Not all 81 Sudoku cells are visible")
    return board


def sudoku_test_digits(board: dict[tuple[int, int], tuple[Node, int | None]]) -> tuple[Node, int, int | None]:
    for (r, c), (node, value) in board.items():
        if value is not None or not node.desc.endswith("candidates none"):
            continue
        peers = {digit for (rr, cc), (_, digit) in board.items()
                 if digit is not None and (rr == r or cc == c or ((rr-1)//3, (cc-1)//3) == ((r-1)//3, (c-1)//3))}
        legal = sorted(set(range(1, 10)) - peers)
        if legal:
            return node, legal[0], min(peers) if peers else None
    raise Failed("No empty Sudoku cell with a conflict-free digit available")


def tilt_racer_state(nodes: list[Node]) -> str:
    """Only explicit, mutually exclusive controls can establish race state."""
    pause, resume = select(nodes, "Pause"), select(nodes, "Resume")
    restart, library = select(nodes, "Restart"), select(nodes, "Library")
    field = select(nodes, "Lua playfield")
    crash = any(re.fullmatch(r"Crash! [0-9]+(?:\.[0-9]+)? km", value)
                for n in nodes for value in (n.text, n.desc))
    if crash and restart and library and field and not (pause or resume):
        return "crash"
    if pause and field and not (crash or resume or restart or library):
        return "active"
    if resume and not (crash or pause or restart or library):
        return "paused"
    raise Failed("Tilt Racer state ambiguous: expected active Pause, paused Resume or explicit Crash/Restart/Library")


def current_focus(dump: str) -> tuple[str, str] | None:
    """Return the single unambiguous (window token, package) focus record.

    Pixel 7 exposes mCurrentFocus in the full window dump, not necessarily
    in the windows-only dump. Never infer focus from mFocusedApp or an activity
    record: a dialog or lock screen can own the actual input window.
    """
    observed = set()
    for value in re.findall(r"(?m)^[ \t]*mCurrentFocus=([^\r\n]*)", dump):
        match = re.fullmatch(r"Window\{([^\s}]+)\s+u\d+\s+([^\s}/]+)(?:/[^\s}]+)?\}", value.strip())
        if match is None:
            return None  # Null or unrecognized focus is not proof.
        observed.add(match.groups())
    return next(iter(observed)) if len(observed) == 1 else None


def focus_token(dump: str, package: str) -> str | None:
    focus = current_focus(dump)
    return focus[0] if focus is not None and focus[1] == package else None


def window_attrs(section: str) -> str | None:
    """Read only an explicit, balanced mAttrs record from the focused window."""
    records = list(re.finditer(r"(?m)^[ \t]*mAttrs=\{", section))
    if len(records) != 1:
        return None
    start = records[0].end()
    depth = 1
    for pos in range(start, len(section)):
        if section[pos] == "{":
            depth += 1
        elif section[pos] == "}":
            depth -= 1
            if depth == 0:
                return section[start:pos]
    return None


def keep_screen_flag(dump: str, package: str) -> bool | None:
    token = focus_token(dump, package)
    if token is None:
        return None
    headers = list(re.finditer(r"(?m)^[ \t]*Window #\d+ Window\{([^\s}]+)\s+u\d+\s+([^\s}/]+)(?=[/ \t}])", dump))
    matches = []
    for index, header in enumerate(headers):
        if header.group(1) == token:
            if header.group(2) != package:
                return None
            end = headers[index + 1].start() if index + 1 < len(headers) else len(dump)
            matches.append(dump[header.end():end])
    if len(matches) != 1:
        return None
    attrs = window_attrs(matches[0])
    if attrs is None:
        return None
    values = re.findall(r"(?m)(?:^|[ \t])fl=([^\r\n}]+)", attrs)
    if len(values) != 1:
        return None
    flags = re.split(r"\s+[a-z][A-Za-z0-9_]*=", values[0], maxsplit=1)[0].strip()
    if re.fullmatch(r"0x[\da-fA-F]+", flags):
        return bool(int(flags, 16) & 0x80)
    if flags == "0":
        return False
    if re.fullmatch(r"[A-Z0-9_| ]+", flags):
        return "KEEP_SCREEN_ON" in re.split(r"[| ]+", flags)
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


def status_match(nodes: list[Node], pattern: str) -> re.Match | None:
    """Match a complete, unique accessibility status value, never an arbitrary caption."""
    values = {value for n in nodes if n.enabled for value in (n.text, n.desc)
              if value and re.fullmatch(pattern, value)}
    if len(values) > 1:
        raise Blocked(f"Ambiguous gameplay status for {pattern!r}")
    return re.fullmatch(pattern, next(iter(values))) if values else None


def crop_image(data: bytes, bounds: tuple[int, int, int, int]):
    try:
        from PIL import Image
    except ImportError as exc:
        raise Blocked("Install Pillow in the QA venv for gameplay pixel checks") from exc
    x1, y1, x2, y2 = bounds
    width, height = png_size(data)
    require(0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height,
            "Observed gameplay bounds outside screenshot")
    with Image.open(io.BytesIO(data)) as image:
        return image.convert("RGB").crop(bounds)


def color_mask(image, rgb: tuple[int, int, int], tolerance: int = 3):
    from PIL import ImageChops
    channels = [channel.point([255 if abs(i - v) <= tolerance else 0 for i in range(256)])
                for channel, v in zip(image.split(), rgb)]
    return ImageChops.multiply(ImageChops.multiply(channels[0], channels[1]), channels[2])


def color_center(image, rgb: tuple[int, int, int], minimum: int, label: str) -> tuple[float, float]:
    mask = color_mask(image, rgb)
    count = mask.histogram()[255]
    if count < minimum:
        raise Blocked(f"Could not isolate {label} pixels ({count} observed)")
    width = image.width
    points = [i for i, value in enumerate(mask.tobytes()) if value]
    return sum(i % width for i in points) / count, sum(i // width for i in points) / count


def square_playfield(image, rgb: tuple[int, int, int], label: str):
    box = color_mask(image, rgb).getbbox()
    if box is None:
        raise Blocked(f"No {label} playfield pixels")
    x1, y1, x2, y2 = box
    w, h = x2-x1, y2-y1
    if min(w, h) < 120 or abs(w-h) > max(w,h)*0.05:
        raise Blocked(f"Could not isolate square {label} playfield: {box}")
    return image.crop(box), box


def bricks_positions(data: bytes, bounds: tuple[int, int, int, int]) -> tuple[float, float]:
    field, _ = square_playfield(crop_image(data, bounds), (29,21,64), "Bricks")
    # Wall contains ordinary coloured bricks. Its solid turquoise paddle is
    # in the bottom quarter; only the ball has a white core in the interior.
    lower = field.crop((0, int(field.height*.75), field.width, field.height))
    paddle_x, _ = color_center(lower, (47,208,181), 30, "Bricks paddle")
    margin = max(2, int(field.width*.02))
    inside = field.crop((margin, margin, field.width-margin, field.height-margin))
    _, ball_y = color_center(inside, (255,255,255), 15, "Bricks ball")
    return paddle_x/field.width, (ball_y+margin)/field.height


def snake_positions(data: bytes, bounds: tuple[int, int, int, int]) -> tuple[tuple[float,float], tuple[float,float], tuple[int,int,int,int]]:
    field, box = square_playfield(crop_image(data, bounds), (16,48,31), "Snake")
    x, y = color_center(field, (139,224,78), 30, "Snake head")
    bx, by = color_center(field, (46,158,76), 30, "Snake body")
    return ((x/field.width, y/field.height), (bx/field.width, by/field.height),
            (bounds[0]+box[0], bounds[1]+box[1], bounds[0]+box[2], bounds[1]+box[3]))


def snake_turn(head: tuple[float,float], body: tuple[float,float]) -> tuple[bool,bool]:
    # Send a perpendicular swipe towards the larger clear half of the field.
    # The head/body centroid is reliable immediately after a fresh start.
    dx, dy = head[0]-body[0], head[1]-body[1]
    require(max(abs(dx), abs(dy)) >= .02, "Snake head/body direction indeterminate")
    return (False, head[1] < .5) if abs(dx) > abs(dy) else (True, head[0] > .5)


def changed_pixels(before: bytes, after: bytes, bounds: tuple[int,int,int,int]) -> float:
    from PIL import ImageChops
    a, b = crop_image(before, bounds), crop_image(after, bounds)
    # Ignore minor compression/antialiasing changes; this is rendering evidence,
    # not attribution of the change to the input in an animated scene.
    diff = ImageChops.difference(a, b)
    r, g, blue = diff.split()
    mask = ImageChops.lighter(ImageChops.lighter(r,g),blue).point([255 if i>=24 else 0 for i in range(256)])
    return mask.histogram()[255] / (a.width*a.height)


def melons_arc(data: bytes, bounds: tuple[int,int,int,int], marker: tuple[float,float]) -> dict:
    """Identify small dark components with bright outlines, as rendered by drawAimArc."""
    image = crop_image(data, bounds)
    w,h = image.size
    mask = color_mask(image, (28,35,49))
    points = {(i%w,i//w) for i,v in enumerate(mask.tobytes()) if v}
    pixels = image.load()
    dots = []
    while points:
        seed = points.pop()
        component, todo = [seed], [seed]
        while todo:
            x,y = todo.pop()
            for other in ((x-1,y),(x+1,y),(x,y-1),(x,y+1)):
                if other in points:
                    points.remove(other)
                    todo.append(other)
                    component.append(other)
        if not 3 <= len(component) <= 160:
            continue
        xs,ys = zip(*component)
        l,r,t,b = min(xs),max(xs),min(ys),max(ys)
        if not (2 <= r-l+1 <= 14 and 2 <= b-t+1 <= 14 and 8<l<r<w-8 and 8<t<b<h-8):
            continue
        white = sum(min(pixels[x,y])>=200 and max(pixels[x,y])-min(pixels[x,y])<=40
                    for x in range(l-3,r+4) for y in range(t-3,b+4))
        if white >= 5:
            dots.append((sum(xs)/len(xs),sum(ys)/len(ys)))
    # Level 1-1/1-2 have a forward, wall/ground/edge-terminated arc. Discard
    # unrelated art beyond the marker, then require a path from near the launch
    # side to the marker, rather than a handful of dots ending mid-air.
    dots = sorted(p for p in dots if p[0] <= marker[0]+12)
    nearest = min((abs(x-marker[0])+abs(y-marker[1]) for x,y in dots),default=float("inf"))
    require(len(dots)>=5 and dots[0][0] <= .30*w, "Insufficient outlined trajectory dots from launch side")
    require(dots[-1][0]-dots[0][0] >= .12*w and nearest <= .13*w,
            "Trajectory dots do not extend near the predicted endpoint")
    require(max(b[0]-a[0] for a,b in zip(dots,dots[1:])) <= .16*w,
            "Large gap in trajectory preview")
    return {"dots":len(dots),"first":dots[0],"last":dots[-1],"nearest_marker_px":nearest}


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
        # A single full snapshot contains both current input focus and window flags.
        # A separate windows-only dump can omit mCurrentFocus on Pixel 7.
        return self.shell("dumpsys", "window")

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

    def snake_burst(self, again: Node, pause: Node, square: tuple[int,int,int,int],
                    horizontal: bool, reverse: bool, settle_ms: int) -> tuple[bytes,bytes,str]:
        """A bounded, device-local restart/turn/capture/pause sequence.

        All targets are from the focused game's observed terminal UI. No
        host image decoding or full-window dump is interleaved before the
        turn. Drag-end is when Snake consumes the gesture.
        """
        require(settle_ms in (180, 240, 300), "Invalid Snake sample delay")
        x1,y1,x2,y2 = square
        if horizontal:
            start,end = (x1+(x2-x1)//4,(y1+y2)//2),(x1+3*(x2-x1)//4,(y1+y2)//2)
        else:
            start,end = ((x1+x2)//2,y1+3*(y2-y1)//4),((x1+x2)//2,y1+(y2-y1)//4)
        if reverse:
            start,end = end,start
        ax,ay = again.centre
        px,py = pause.centre
        remote = self.shell("mktemp", "-d", "/data/local/tmp/sable-snake-XXXXXX").strip()
        if not re.fullmatch(r"/data/local/tmp/sable-snake-[A-Za-z0-9]{6}",remote):
            raise Blocked("Unexpected Snake evidence temporary path")
        try:
            # A single shell round trip avoids spending the short first life
            # on USB transfers, PIL processing and UI Automator idle waits.
            command = (
                f"set -e; input tap {ax} {ay}; sleep 0.12; "
                f"screencap -p {remote}/before.png; "
                f"input swipe {start[0]} {start[1]} {end[0]} {end[1]} 100; "
                f"sleep {settle_ms/1000:.3f}; screencap -p {remote}/after.png; "
                f"dumpsys window > {remote}/window.txt; input tap {px} {py}"
            )
            self.shell(command, timeout=15)
            before = self.call("exec-out","cat",remote+"/before.png",binary=True)
            after = self.call("exec-out","cat",remote+"/after.png",binary=True)
            active_window = self.call("exec-out","cat",remote+"/window.txt")
            assert isinstance(before,bytes) and isinstance(after,bytes) and isinstance(active_window,str)
            png_size(before)
            png_size(after)
            return before,after,active_window
        finally:
            # Remove only the known temporary evidence files, never app data.
            try:
                self.shell("rm","-f",remote+"/before.png",remote+"/after.png",remote+"/window.txt")
                self.shell("rmdir",remote)
            except Blocked:
                pass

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
    def __init__(self, adb: ADB, out: Path, fresh: bool, idle_check: bool = False, melons_level: str = "1-1"):
        self.adb, self.out, self.fresh, self.idle_check = adb, out, fresh, idle_check
        self.melons_level = melons_level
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
            picker = self.tree("level-picker")
            level = select(picker, self.melons_level)
            if level is None:
                raise Blocked(f"World 1 level {self.melons_level} not visible; select World 1 without deleting progress")
            lx,ly=level.centre
            lh=level.bounds[3]-level.bounds[1]
            if any(n.matches("locked") and abs(n.centre[0]-lx)<lh and 0<n.centre[1]-ly<2.5*lh for n in picker):
                raise Blocked(f"Bitter Melons {self.melons_level} is locked; do not clear or manipulate saved progress")
            self.foreground()
            self.adb.tap(level)
            time.sleep(2.5)
        self.flag(True, "active")

    def wait_nodes(self, tag: str, predicate, attempts: int = 4) -> list[Node]:
        for attempt in range(attempts):
            nodes = self.tree(f"{tag}-{attempt+1}")
            if predicate(nodes):
                return nodes
            time.sleep(.3)
        raise Failed(f"Expected live gameplay state did not appear: {tag}")

    def frame_bytes(self, tag: str) -> bytes:
        return self.capture(tag).read_bytes()

    def target_tap(self, board: Node, x: float, y: float) -> None:
        # Only source-defined points within a currently observed game board.
        require(0 < x < 1 and 0 < y < 1, "Touch point outside observed playfield")
        self.foreground()
        x1,y1,x2,y2 = board.bounds
        width,height = png_size(self.adb.screenshot())
        require(0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height, "Game board outside screenshot")
        point = (int(x1+x*(x2-x1)),int(y1+y*(y2-y1)))
        self.write(f"touch-{x}-{y}",json.dumps({"board":board.bounds,"point":point}).encode(),"json")
        self.adb.shell("input","tap",*map(str,point))

    def held_touch(self, node: Node, ms: int = 650) -> None:
        self.foreground()
        x,y = node.centre
        width,height = png_size(self.adb.screenshot())
        require(0 <= x < width and 0 <= y < height, "Hold target outside screenshot")
        self.adb.shell("input","swipe",*map(str,(x,y,x,y,ms)))

    def metrics(self, **values) -> None:
        self.write("gameplay-metrics",json.dumps(values,indent=2).encode(),"json")

    def bricks_live(self) -> str:
        self.click("Wall")
        nodes = self.wait_nodes("wall-entry",lambda ns: status_match(ns,r".*1-1 Wall(?: · .*)?") and select(ns,"Launch"))
        board,launch = select(nodes,"Game board"),select(nodes,"Launch")
        require(board is not None, "Bricks live board missing")
        first = self.frame_bytes("wall-before-drag")
        paddle0, _ = bricks_positions(first,board.bounds)
        _,box = square_playfield(crop_image(first,board.bounds),(29,21,64),"Bricks")
        x1,y1,x2,y2 = board.bounds
        square = (x1+box[0],y1+box[1],x1+box[2],y1+box[3])
        self.foreground()
        self.adb.swipe(square,reverse=paddle0>.5)
        moved = self.frame_bytes("wall-after-drag")
        paddle1,ball0 = bricks_positions(moved,board.bounds)
        require(abs(paddle1-paddle0) >= .10,"Bricks paddle did not move after drag")
        self.foreground()
        self.adb.tap(launch)
        # Board can recenter when Launch disappears; the field's own colour
        # box makes positions comparable independently of that panel shift.
        time.sleep(.35)
        flying = self.frame_bytes("wall-after-launch")
        _,ball1 = bricks_positions(flying,board.bounds)
        require(ball0-ball1 >= .03,"Bricks ball did not visibly rise after Launch")
        self.flag(True,"live")
        self.metrics(paddle_before=paddle0,paddle_after=paddle1,ball_y_before=ball0,ball_y_after=ball1)
        self.pause_resume("bricks")
        return "REVIEW: Wall 1-1 entered; paddle displacement and upward ball launch measured; live/pause/resume window flags asserted; full rules and visual comfort remain review"

    def gravel_live(self) -> str:
        self.click("Gravel")
        self.click("Day trail")
        self.click("Ride  (Enter)")
        nodes = self.wait_nodes("riding",lambda ns: status_match(ns,r"[\d,]+\s+x\d+ · .+ · gate \d+") and all(select(ns,v) for v in ("Hop","Pedal","Brake")),attempts=5)
        self.flag(True,"live")
        before = self.frame_bytes("riding-before-input")
        board = select(nodes,"Game board")
        require(board is not None,"Gravel riding board missing")
        self.foreground()
        self.adb.tap(select(nodes,"Hop"))
        self.foreground()
        self.adb.swipe(board.bounds)
        self.held_touch(select(nodes,"Pedal"))
        after = self.frame_bytes("riding-after-input")
        change = changed_pixels(before,after,board.bounds)
        self.metrics(riding_status=status_match(nodes,r"[\d,]+\s+x\d+ · .+ · gate \d+").group(),render_changed_fraction=change)
        self.pause_resume("gravelgears")
        return "REVIEW: Gravel day trail entered with riding HUD and Hop/Pedal/Brake controls; hop, steer and pedal dispatched; live/pause/resume flags asserted; individual action effects and sensor response remain review"

    def gridrunner_live(self) -> str:
        nodes = self.tree("garage")
        require(status_match(nodes,r"Best \d+(?:\.\d+)? km · Garage") is not None,"Expected Grid Runner garage")
        board = select(nodes,"Game board")
        require(board is not None,"Grid Runner garage board missing")
        # GrRenderer.LAUNCH_TOP=.78, LAUNCH_BOTTOM=.875; source-defined hit region.
        self.target_tap(board,.5,.8275)
        pattern = r"(\d+\.\d+) km · \d+ CR · \d+ km/h · Stage \d+ · .+"
        nodes = self.wait_nodes("gridrunner-riding",lambda ns: status_match(ns,pattern) and select(ns,"Surge"))
        self.flag(True,"live")
        first = float(status_match(nodes,pattern).group(1))
        before = self.frame_bytes("race-before-steer")
        board = select(nodes,"Game board")
        require(board is not None,"Grid Runner riding board missing")
        self.target_tap(board,.75,.55)  # tap right road side: source detectTapGestures
        self.held_touch(select(nodes,"Surge"))
        after = self.frame_bytes("race-after-steer")
        newer = self.wait_nodes("distance-progress",lambda ns: (m:=status_match(ns,pattern)) and float(m.group(1))>first,attempts=3)
        second = float(status_match(newer,pattern).group(1))
        self.metrics(distance_before_km=first,distance_after_km=second,
                     render_changed_fraction=changed_pixels(before,after,board.bounds))
        self.pause_resume("gridrunner")
        return "REVIEW: garage Launch entered live Stage; race distance advanced; steering tap and surge hold dispatched; live/pause/resume flags asserted; lane-specific response remains visual review"

    def tartarus_live(self) -> str:
        self.click("GATE 01: ASPHODEL")
        pattern = r"\d+ HP · .+ · wave \d+"
        nodes = self.wait_nodes("gate-combat",lambda ns: status_match(ns,pattern) and all(select(ns,v) for v in ("Turn","Dash","Fire")),attempts=5)
        self.flag(True,"live")
        before = self.frame_bytes("combat-before-input")
        board = select(nodes,"Game board")
        require(board is not None,"Tartarus combat board missing")
        self.foreground()
        self.adb.tap(select(nodes,"Turn"))
        self.foreground()
        self.adb.swipe(board.bounds)
        self.foreground()
        self.adb.tap(select(nodes,"Dash"))
        self.held_touch(select(nodes,"Fire"))
        after = self.frame_bytes("combat-after-input")
        change = changed_pixels(before,after,board.bounds)
        require(change >= .005,"Tartarus combat view did not visibly change after input")
        self.metrics(combat_status=status_match(nodes,pattern).group(),render_changed_fraction=change)
        self.pause_resume("tartarus")
        return "REVIEW: Gate 01 entered HP/wave combat HUD with Turn/Dash/Fire; turn, look drag, dash and fire dispatched, arena rendering changed; live/pause/resume flags asserted; joystick movement, shot/hit and dash-specific effects remain review"

    def snake_live(self) -> str:
        # Normal speed reaches a wall before the R4 host-side screenshot
        # decode + focus check + 450ms drag has completed (Pixel 7 R4).
        # Plan using the terminal board, then restart/turn/pause locally.
        # No game settings, speed, app data or device settings are changed.
        for attempt in range(1,4):
            tag=f"snake-{attempt}"
            nodes=self.wait_nodes(f"{tag}-terminal",lambda ns: select(ns,"Play again"))
            board,pause,again=(select(nodes,label) for label in ("Game board","Pause","Play again"))
            require(board is not None and pause is not None and again is not None,"Snake terminal controls missing")
            require(status_match(nodes,r"Game over · score · best \d+") is not None,
                    "Snake restart requires explicit game-over HUD")
            terminal=self.frame_bytes(f"{tag}-terminal-board")
            _,_,square=snake_positions(terminal,board.bounds)
            # Every observed fresh Pixel 7 start heads right; a previous
            # retry might have died heading another way. Plan an upward
            # swipe and independently verify the *fresh* heading below.
            horizontal,reverse=False,False
            width,height=png_size(terminal)
            require(all(0 <= n.centre[0] < width and 0 <= n.centre[1] < height
                        for n in (pause,again)),"Snake action outside observed screenshot")
            self.foreground()
            before,after,window=self.adb.snake_burst(again,pause,square,horizontal,reverse,(180,240,300)[attempt-1])
            self.write(f"{tag}-before-turn",before,"png")
            self.write(f"{tag}-after-turn",after,"png")
            self.foreground()
            token=focus_token(window,self.package)
            active=keep_screen_flag(window,self.package)
            self.write(f"window-{tag}-active",json.dumps({"package":self.package,"focused_token":token,
                       "keep_screen_on":active},indent=2).encode(),"json")
            if token is None or active is None:
                raise Blocked("Snake burst had no unambiguous focused active-window attributes")
            paused=self.tree(f"{tag}-paused-controls")
            resume=select(paused,"Resume")
            require(resume is not None,"Snake pause menu missing Resume")
            self.flag(False,f"{tag}-paused")
            self.capture(f"{tag}-paused")
            ended=select(paused,"Play again") is not None
            first,first_body,fresh_square=snake_positions(before,board.bounds)
            moved,_,after_square=snake_positions(after,board.bounds)
            axis=0 if horizontal else 1
            sign=-1 if (horizontal and reverse) or (not horizontal and not reverse) else 1
            dx,dy=first[0]-first_body[0],first[1]-first_body[1]
            perpendicular=(not horizontal and abs(dx)>abs(dy) and abs(dx)>=.02) or (
                horizontal and abs(dy)>abs(dx) and abs(dy)>=.02)
            delta=(moved[axis]-first[axis])*sign
            fresh_head=all(.075 < value < .925 for value in first)
            # The board shifts slightly when Play again disappears. The
            # planned stroke must still be inside both observed live squares.
            sx1,sy1,sx2,sy2=square
            points=(((sx1+(sx2-sx1)//4,(sy1+sy2)//2),(sx1+3*(sx2-sx1)//4,(sy1+sy2)//2))
                    if horizontal else (((sx1+sx2)//2,sy1+(sy2-sy1)//4),((sx1+sx2)//2,sy1+3*(sy2-sy1)//4)))
            inside=all(b[0]<x<b[2] and b[1]<y<b[3] for b in (fresh_square,after_square) for x,y in points)
            self.write(f"{tag}-turn-metrics",json.dumps({"head_before":first,"head_after":moved,
                       "body_before":first_body,"horizontal":horizontal,"reverse":reverse,
                       "requested_delta":delta,"perpendicular":perpendicular,"fresh_head_clear_of_edges":fresh_head,
                       "stroke_inside_live_board":inside,
                       "game_over_at_pause":ended,"swipe_ms":100,"settle_ms":(180,240,300)[attempt-1]},
                       indent=2).encode(),"json")
            # Retain early deaths without claiming a successful live pause.
            # Restart only from a subsequently observed game-over screen.
            if ended:
                if attempt==3:
                    raise Blocked("Snake reached game over before live pause on three timed attempts; touch outcome unqualified")
                self.foreground()
                self.adb.tap(resume)
                continue
            require(active is True,"Snake live window missing KEEP_SCREEN_ON")
            if not fresh_head or not perpendicular or not inside:
                raise Blocked("Snake fresh head, initial heading or live stroke bounds could not be established")
            require(delta >= .025,"Snake remained live but did not demonstrate movement in the requested turn direction")
            self.foreground()
            self.adb.tap(resume)
            self.flag(True,f"{tag}-resumed")
            self.capture(f"{tag}-resumed")
            self.metrics(head_before=first,head_after=moved,horizontal=horizontal,reverse=reverse,
                         requested_delta=delta,game_over_at_pause=False)
            return "REVIEW: Snake head moved in requested perpendicular direction before live pause (no Play again in pause menu); active/pause/resume flags asserted; long-run mechanics remain review"
        raise Blocked("Snake live turn/pause unqualified")

    def melons_live(self) -> str:
        width,height=png_size(self.adb.screenshot())
        require(width>height,"Pixel 7 Bitter Melons must be landscape")
        level = re.escape(self.melons_level)
        pattern=rf"\d+ · (\d+)° (\d+)% · {level} .+ · melons \d+"
        nodes=self.wait_nodes("melons-selected",lambda ns: status_match(ns,pattern) and select(ns,"Fire"))
        playfield=select(nodes,"Bitter Melons playfield")
        require(playfield is not None,"Bitter Melons playfield missing")
        before=self.frame_bytes("aim-before")
        first,dark0=melons_pixels(before,playfield.bounds)
        arc0=melons_arc(before,playfield.bounds,first)
        aim0=status_match(nodes,pattern).groups()
        self.foreground()
        self.adb.swipe(playfield.bounds,horizontal=True,reverse=int(aim0[1])>=95)
        changed=self.wait_nodes("aim-changed",lambda ns: (m:=status_match(ns,pattern)) and m.groups()!=aim0)
        aim1=status_match(changed,pattern).groups()
        after=self.frame_bytes("changed-aim")
        second,dark1=melons_pixels(after,playfield.bounds)
        arc1=melons_arc(after,playfield.bounds,second)
        require(abs(second[0]-first[0])+abs(second[1]-first[1])>=4,"Impact marker did not move after aim/power gesture")
        self.write("trajectory-pixels",json.dumps({"level":self.melons_level,"before":first,"after":second,
                   "dark_edge_fractions":[dark0,dark1],"aim_before":aim0,"aim_after":aim1,"arc_before":arc0,"arc_after":arc1},indent=2).encode(),"json")
        self.pause_resume("melons")
        return f"REVIEW: level {self.melons_level} selected; angle/power changed, outlined dots extend near moving impact marker, wide-edge coverage and active/pause/resume flags asserted; collision physics and visual quality remain review"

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
        board = sudoku_board(nodes)
        cells = [node for node, _ in board.values()]
        controls = [select(nodes, label) for label in ("Notes OFF", "Undo", "Erase", *(f"Digit {i}" for i in range(1, 10)))]
        width, height = png_size(self.adb.screenshot())
        require(height > width, "Pixel 7 Sudoku must be portrait")
        require(all(n and 0 <= n.bounds[0] < n.bounds[2] <= width and 0 <= n.bounds[1] < n.bounds[3] <= height for n in controls + cells), "Board or controls outside screenshot")
        require(len({n.centre for n in controls if n}) == 12, "Sudoku controls overlap or have duplicate centres")
        empty, legal_digit, conflicting_digit = sudoku_test_digits(board)
        self.write("answer-selection", json.dumps({"cell": empty.desc, "legal_digit": legal_digit,
                   "conflicting_digit": conflicting_digit}, indent=2).encode(), "json")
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
        if conflicting_digit is not None:
            self.click(f"Digit {conflicting_digit}")
            self.find("CONFLICT")
            self.find(f"{prefix}, candidates 2, 7")
            self.capture("conflict-rejected")
        self.click(f"Digit {legal_digit}")
        self.find(f"{prefix}, {legal_digit}")
        self.click("Undo")
        self.find(f"{prefix}, candidates 2, 7")
        self.capture("pencil-undo")
        if self.idle_check:
            self.wait_actual_timeout()
        self.pause_resume("sudoku")
        return "81 cells; 12 fixed controls; candidate toggle, undo, erase, conflict-free answer separation and pause window flags asserted" + ("; conflicting answer rejected" if conflicting_digit is not None else "") + ("; actual idle timeout exceeded awake" if self.idle_check else "")

    def native(self, flavor: str) -> str:
        if flavor == "sudoku":
            return self.sudoku()
        self.enter_native(flavor)
        self.capture("active")
        targeted = {"bricks":self.bricks_live,"gravelgears":self.gravel_live,
                    "gridrunner":self.gridrunner_live,"tartarus":self.tartarus_live,
                    "snake":self.snake_live,"melons":self.melons_live}
        if flavor in targeted:
            return targeted[flavor]()
        if flavor in ("game2048", "reversi"):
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

    def racer_pause_resume(self) -> tuple[int, int, int, int]:
        # A real loss is not a successful pause. Retain every attempt and
        # restart only on the specifically observed terminal game state.
        for attempt in range(1, 4):
            tag = f"race-{attempt}"
            nodes = self.tree(f"{tag}-before-pause")
            state = tilt_racer_state(nodes)
            if state == "active":
                try:
                    self.flag(True, f"{tag}-active")
                except Failed:
                    nodes = self.tree(f"{tag}-active-transition")
                    if tilt_racer_state(nodes) != "crash":
                        raise
                if tilt_racer_state(nodes) == "active":
                    field_bounds = select(nodes, "Lua playfield").bounds
                    self.capture(f"{tag}-active")
                    self.adb.tap(select(nodes, "Pause"))
                    time.sleep(0.4)
                    nodes = self.tree(f"{tag}-after-pause")
                    if tilt_racer_state(nodes) == "paused":
                        self.flag(False, f"{tag}-paused")
                        self.capture(f"{tag}-paused")
                        self.adb.tap(select(nodes, "Resume"))
                        try:
                            self.flag(True, f"{tag}-resumed")
                        except Failed:
                            nodes = self.tree(f"{tag}-resume-transition")
                            if tilt_racer_state(nodes) != "crash":
                                raise
                        else:
                            self.capture(f"{tag}-resumed")
                            return field_bounds
            require(tilt_racer_state(nodes) == "crash", "Tilt Racer did not demonstrate actual pause and resume")
            self.flag(False, f"{tag}-crash")
            self.capture(f"{tag}-crash")
            if attempt < 3:
                self.adb.tap(select(nodes, "Restart"))
                time.sleep(0.4)
        raise Failed("Tilt Racer ended before an observed pause/resume on all 3 attempts")

    def racer_return(self) -> None:
        nodes = self.tree("race-after-swipe")
        if tilt_racer_state(nodes) == "active":
            self.adb.tap(select(nodes, "Pause"))
            time.sleep(0.4)
            nodes = self.tree("race-return-state")
        state = tilt_racer_state(nodes)
        require(state in ("paused", "crash"), "Tilt Racer did not reach pause or explicit crash after swipe")
        self.flag(False, "race-before-library")
        self.capture("race-before-library")
        self.click("Quit to library" if state == "paused" else "Library")
        self.find("games")  # the actual library header, not a stale activity flag
        self.flag(False, "library-return")
        self.capture("library-return")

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
        if name == "Tilt Racer":
            field_bounds = self.racer_pause_resume()
            self.foreground()
            self.adb.swipe(field_bounds)
            self.capture("swipe")
            self.racer_return()
            return "REVIEW: Tilt Racer actual pause/resume asserted before swipe; explicit race-end handling and library return asserted; mechanics and visuals remain review items"
        if name in ("Ball Maze","Tilt Circuit"):
            if name == "Tilt Circuit":
                self.click("Easy")
            self.click("Start")
            pattern = (r"\d+ of \d+ home · (\d+\.\d+) s" if name=="Ball Maze"
                       else r"Lap \d+/\d+ · (\d+\.\d+) s · (?:1st|2nd|3rd)(?: · .+)?")
            nodes=self.wait_nodes("lua-live-start",lambda ns: status_match(ns,pattern) and select(ns,"Lua playfield"),attempts=5)
            self.flag(True,"live")
            clock0=float(status_match(nodes,pattern).group(1))
            before=self.frame_bytes("live-before-swipe")
            board=select(nodes,"Lua playfield")
            self.foreground()
            self.adb.swipe(board.bounds)
            after=self.frame_bytes("live-after-swipe")
            later=self.wait_nodes("lua-clock-progress",lambda ns:(m:=status_match(ns,pattern)) and float(m.group(1))>clock0)
            clock1=float(status_match(later,pattern).group(1))
            self.metrics(clock_before_s=clock0,clock_after_s=clock1,render_changed_fraction=changed_pixels(before,after,board.bounds))
            self.pause_resume("console")
            self.adb.key("KEYCODE_BACK")
            time.sleep(.5)
            self.flag(False,"paused-again")
            self.adb.key("KEYCODE_BACK")
            time.sleep(.5)
            self.find("games")
            self.flag(False,"library-return")
            return "REVIEW: live maze/circuit started; game clock advanced, touch steering dispatched; active/pause/resume/library window flags asserted; actual steering and sensor mechanics remain review"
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
        return "REVIEW: bundled title opened; swipe dispatched; active/pause/resume/library window flags asserted; sensor, actual game mechanics and visuals remain review items" + ("; actual idle timeout exceeded awake" if self.idle_check and name == "Motion 2048" else "")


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
    parser.add_argument("--lua-title", choices=LUA_GAMES, action="append", help="repeat to select bundled titles; requires --only console")
    parser.add_argument("--melons-level", choices=("1-1","1-2"), help="select World 1 level for Melons; default 1-1; requires --only melons")
    apk_mode = parser.add_mutually_exclusive_group()
    apk_mode.add_argument("--install-staged", action="store_true", help="install verified APKs from .sable-qa/apks")
    apk_mode.add_argument("--verify-staged", action="store_true", help="verify staged receipt and checksums without reinstalling; owner must confirm previously installed APKs")
    parser.add_argument("--version", default="1.0.1")
    parser.add_argument("--allow-new-runs", action="store_true", help="required; starts game sessions/puzzles and may alter local scores")
    parser.add_argument("--idle-check", action="store_true", help="wait configured timeout + 5s during Sudoku and Motion 2048; never change system settings")
    parser.add_argument("--fresh-session", action="store_true", help="force-stop each target before launch; unsaved current runs may be lost")
    args = parser.parse_args(argv)
    if args.lua_title and (not args.only or "console" not in args.only):
        parser.error("--lua-title requires --only console")
    if args.melons_level and (not args.only or "melons" not in args.only):
        parser.error("--melons-level requires --only melons")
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
    runner = Runner(adb, out, args.fresh_session, args.idle_check, args.melons_level or "1-1")
    try:
        require(adb.call("get-state").strip() == "device", "Selected serial is not connected/authorized")
        model = adb.shell("getprop", "ro.product.model").strip()
        api = adb.shell("getprop", "ro.build.version.sdk").strip()
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=qa.REPO_ROOT, text=True).strip()
        (out / "DEVICE.json").write_text(json.dumps({"model": model, "api": api, "commit": commit, "serial": args.serial,
            "qa_runner_sha256": sha256(Path(__file__).resolve()),
            "apk_mode": "install-staged" if args.install_staged else "verify-staged" if args.verify_staged else "preinstalled-unverified",
            "selected_flavors": list(dict.fromkeys(args.only or FLAVORS)),
            "selected_lua_titles": list(dict.fromkeys(args.lua_title or LUA_GAMES)) if "console" in (args.only or FLAVORS) else [],
            "idle_check": args.idle_check,
            "melons_level": runner.melons_level if "melons" in (args.only or FLAVORS) else None,
            "screen_timeout_ms": adb.shell("settings", "get", "system", "screen_off_timeout").strip(),
            "stay_on_while_plugged_in": adb.shell("settings", "get", "global", "stay_on_while_plugged_in").strip()}, indent=2) + "\n")
        started = adb.shell("date", "+%m-%dT%H:%M:%S").strip().replace("T", " ") + ".000"
        if not re.fullmatch(r"\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.000", started):
            raise Blocked("Cannot establish device logcat time boundary")
        selected = tuple(dict.fromkeys(args.only or FLAVORS))
        if args.install_staged or args.verify_staged:
            apks = validate_apks(root / "apks", args.version, commit)
            print("Verified staged APK inventory and source commit (20 APKs)", flush=True)
            if args.install_staged:
                for flavor in selected:
                    reply = adb.call("install", "-r", str(apks[flavor]), timeout=120)
                    require("Success" in reply, f"Install did not succeed for {flavor}: {reply}")
                    print(f"Installed {apks[flavor].name}", flush=True)
            else:
                print("Reusing previously installed APKs; staged hashes verified, installed bytes not rehashed", flush=True)
        # Stop once before launching anything rather than reporting the same global
        # focus/awake observability failure against every game in the catalog.
        if "mWakefulness=Awake" not in adb.shell("dumpsys", "power"):
            raise Blocked("Device is not awake; unlock it before running QA")
        if current_focus(adb.window()) is None:
            raise Blocked("No unambiguous current input focus in full window dump; unlock device / close dialogs")
        for flavor in selected:
            if flavor == "console":
                for name in tuple(dict.fromkeys(args.lua_title or LUA_GAMES)):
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
