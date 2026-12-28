# Sable Games D09–D16 R4.1 — physical-device automation

Run on the owner's Mac, against a connected, unlocked English-language **Pixel 7** in normal touch mode. This first runner is a touch-device candidate, not a validated keyboard/foldable hardware harness. It uses ADB and UI Automator without changing production permissions or Android instrumentation. Screenshots, accessible hierarchies and observed assertions are real when executed against a physical device. Host tests use synthetic device fixtures only.

## Setup and run

1. Use a local Python 3.10+ venv (`python3 -m venv ~/.venvs/sable-qa`; `source ~/.venvs/sable-qa/bin/activate`; `python -m pip install Pillow`). Pillow is only a host dependency (gameplay colour, trajectory, edge, and visual comparison checks). No Android dependency is added.
2. Run `python -B -m unittest discover -s tools/qa -p 'test_*.py' -v`.
3. Connect Pixel 7 and unlock it. Confirm the intended serial with `adb devices -l`. Keep other apps/background dialogs out of the foreground. If using `--idle-check`, turn off developer Stay awake and set your normal screen timeout to 1–120 s before the test (runner never changes settings). Do not interact while the suite runs.
4. After the candidate is committed, build signed v1.0.1 QA APKs using the existing local signing script. From the repo root, create the private QA workspace and stage the complete signed APK set in its fresh `.sable-qa/apks` directory:

```sh
umask 077
mkdir -p .sable-qa
test ! -L .sable-qa && test ! -e .sable-qa/apks && test ! -L .sable-qa/apks || exit 1
export SABLEGAMES_RELEASE_DIR="$PWD/.sable-qa/apks"
bash tools/build-release.sh /path/to/key.jks KEY_ALIAS 1.0.1
```

Use the correct registered release key (the script prompts for the password). The runner checks all 20 checksum records and SOURCE_COMMIT against local HEAD before installing, then uses `adb install -r` for selected flavors. No release is published. If an APK folder from an earlier run exists, preserve it by moving it to a fresh archive location first; the signing script can overwrite its output. The runner expects `adb` on PATH.
5. Run the two highest-priority apps and Console first (one command, all eight titles):

```sh
python -B tools/qa/device_qa.py --serial YOUR_PIXEL_7_SERIAL \
  --install-staged --version 1.0.1 \
  --only sudoku --only melons --only console \
  --allow-new-runs --fresh-session --idle-check
```

The runner exclusively creates `.sable-qa/actual` for device evidence. It refuses to overwrite any existing directory, file or symlink. Before another run, move the existing evidence (and `.sable-qa/visual-results`, if present) to a fresh archive location of your choice using the shell, then omit `--only` to run the entire catalog. `--fresh-session` explicitly allows force-stop of the selected Sable apps to return to title/library (unsaved in-memory runs may be lost). QA game actions may update game scores/progress. Use a test device/owner-approved test sessions only. No uninstall, `pm clear`, forced downgrades, storage deletion, system-setting writes, arbitrary app taps or installer purchase/install/remove actions. To reuse the exact APKs already installed by an earlier verified run, use `--verify-staged` **instead of** `--install-staged`. This checks the staged 20-file inventory, SHA-256 records and source commit against local HEAD without reinstalling. It does not hash the installed device APK bytes; the owner must confirm they have not been changed since the earlier installation. Without either option the runner uses preinstalled APKs without checking the staged receipts.

### Pixel 7 R2: foreground detection and existing APKs

R1's `dumpsys window windows` lacked `mCurrentFocus` on the owner's Pixel 7, even though `am start -W` succeeded. R2 reads the full `dumpsys window` as one snapshot for focus and the exact focused window's LayoutParams. A stale resumed activity, a different window's flag, missing or conflicting focus, and unreadable flags are not a PASS. A preflight check stops once if the device is asleep or the full dump has no unambiguous input focus. Only package-scoped focus-token/flag results are saved, not the full window dump.

If the signed R1 APKs are already installed, keep HEAD at the APK receipt's source commit while applying the three host-only R2 replacements without committing. Preserve the previous `.sable-qa/actual` output in a fresh archive directory. With Pixel 7 awake and unlocked, confirm Blocks focus and actual flag parsing before resuming the suite:

```sh
SERIAL="YOUR_PIXEL_7_SERIAL"
adb -s "$SERIAL" shell am start -W -n org.sableos.games.blocks/org.sableos.games.MainActivity
PYTHONPATH=tools/qa python -B - "$SERIAL" <<'PYPROBE'
import sys
import device_qa as q
package = q.PREFIX + "blocks"
dump = q.ADB("adb", sys.argv[1]).window()
token = q.focus_token(dump, package)
flag = q.keep_screen_flag(dump, package)
print(f"Blocks focused token: {token}")
print(f"Focused KEEP_SCREEN_ON flag: {flag}")
if token is None or flag is None:
    raise SystemExit(2)
PYPROBE
```

Both True and False flags are readable for this preflight (not a gameplay PASS). If focus or flags are None, stop and report the result. The physical suite still independently asserts False on title/pause and True during active play.

After the probe, run the full catalog with `--verify-staged`, `--allow-new-runs --fresh-session --idle-check`. DEVICE.json includes HEAD, host runner SHA-256 and APK preparation mode, so the installed candidate and uncommitted host-only R2 are distinguishable. Commit host-only fixes after device qualification; no app rebuild is necessary for this correction. Do not change or rewrite SOURCE_COMMIT to make a mismatched APK set pass.

### Pixel 7 R3: targeted correction after R2

R2 completed all 27 scenarios with 2 FAIL, 24 REVIEW and installer PASS; process-health was also PASS. Both reported failures were test-design problems:
- Sudoku's first empty cell was tested with a hard-coded answer 2, which conflicted with row 6, column 1. R3 parses all 81 visible cells, selects a locally conflict-free digit from the actual row, column and box, and (when a conflicting peer exists) proves conflict rejection with notes unchanged. All prior candidate toggle, undo, erase, answer separation and active/pause/resume assertions remain. A locally legal digit is not proof of the complete puzzle solution.
- Tilt Racer displayed the explicit "Crash! 0.16 km" terminal state with Restart and Library before the Pause assertion. R3 asserts actual Pause and Resume first, with bounded recovery (at most two restarts) only for an independently observed crash state with the terminal controls and cleared window flag. It never treats missing Pause alone as proof of a crash or treats a crash as a pause. Then it dispatches the swipe and returns through either an observed pause or explicit race-end state. Outcomes are REVIEW.
- R2's timeout was 300000 ms; it did not run the actual idle test. Set a 60-second timeout manually, keep developer Stay awake OFF and unlock immediately before the targeted run. The runner waits 65 seconds without input during Sudoku and Motion 2048. It does not change settings. Restore your usual timeout after the run.
- `--lua-title` (repeatable, known titles only) requires explicit `--only console`. With no title selection, all eight titles remain selected as before. For R3 retest only Sudoku, Motion 2048 and Tilt Racer with the already installed verified R1 APKs. Preserve the old `.sable-qa/actual` first. DEVICE.json records selected flavors/titles and the idle-check request in addition to the R2 receipt.
- A test restart can alter local score/progress; no app data is cleared. R3 is host-only, so keep HEAD at the R1 APK source commit with the exact R3 changes unstaged until evidence is reviewed. Do not rewrite the source receipt.

```sh
python -B tools/qa/device_qa.py --serial YOUR_PIXEL_7_SERIAL \
  --verify-staged --version 1.0.1 --only sudoku --only console \
  --lua-title "Motion 2048" --lua-title "Tilt Racer" \
  --allow-new-runs --fresh-session --idle-check
```

Do not use this targeted run alone to qualify the full catalog. R2's Bricks, Gravel & Gears, Grid Runner, Tartarus, Ball Maze and Tilt Circuit screenshots were selection/configuration states; Snake reached game over. Retain their REVIEW classifications. Actual gameplay, controls, sensor behavior, pause menu navigation, all-world Melons collision physics and owner visual approval remain distinct acceptance work. No APK is rebuilt or reinstalled for this R3 host-only correction.

### Pixel 7 R4: consolidated live-gameplay coverage

R3's actual device evidence confirms Sudoku and Motion 2048 exceeded the
configured 60-second screen timeout while awake and mStayOn=false; Tilt Racer
completed actual pause/resume, swipe and library return. Preserve R2 and R3
evidence and the verified installed R1 APK set. R4 is host-only and leaves all
previous assertions and fixed-workspace guards in place. The following
targeted command tests the eight outstanding live-gameplay scenarios in one
run, without repeating Sudoku/Motion 2048 idle checks:

```sh
python -B tools/qa/device_qa.py --serial YOUR_PIXEL_7_SERIAL \
  --verify-staged --version 1.0.1 \
  --only bricks --only gravelgears --only gridrunner --only tartarus \
  --only snake --only melons --melons-level 1-2 \
  --only console --lua-title "Ball Maze" --lua-title "Tilt Circuit" \
  --allow-new-runs --fresh-session
```

The R4 checks are:
- Bricks: enter Wall 1-1; measure displacement of the isolated turquoise
  paddle, and upward white ball movement after Launch in the field's own
  coordinate system (the board can recenter when Launch disappears).
- Gravel & Gears: choose Gravel and Day trail; require riding gate/score HUD
  and Hop/Pedal/Brake controls; dispatch Hop, drag steering and pedal hold,
  recording rendered change. This does not isolate the causal effect of
  each action or prove sensor function.
- Grid Runner: enter using the source-defined garage Launch hit region
  (x=.5, y=.8275 of the observed flexible board); assert live Stage and
  distance advances; tap right road side and hold Surge. Lane-specific
  steering effect remains review.
- Tartarus: enter Gate 01 Asphodel; require HP/wave HUD and Turn/Dash/Fire,
  dispatch those actions and a camera drag; record changed arena rendering.
  Joystick and individual movement/shot/hit effects remain review.
- Snake (R4.1): the R4 Pixel 7 frames showed three right-wall deaths
  before the host-decoded 450 ms swipe completed. Derive a short upward
  stroke from the observed square board on the explicit game-over screen;
  restart, capture, swipe (100 ms), capture, read window flags and pause
  in one bounded device-local call. Transfer evidence after the pause,
  independently verify the initial fresh head and perpendicular heading,
  stroke bounds, displacement and focused window flags. Require actual
  pause with Resume and no Play again, then resume. At most three attempts;
  terminal-only attempts are BLOCKED (timing unqualified), never PASS or
  REVIEW; missing movement in a verified live attempt and observed wrong
  window flags remain FAIL. No game preference or device setting changes.
- Melons: `--melons-level` permits the fixed known levels 1-1 and 1-2
  (default 1-1), and requires explicit `--only melons`. Require the selected
  level HUD and Fire control, changed angle/power and marker position, visible
  small outlined path dots reaching near marker, and existing right-edge
  dark-strip checks. The dot detector is a Pixel-7 visual heuristic, not
  exact collision/trajectory physics. Locked or missing requested levels
  block rather than modifying saved progress.
- Ball Maze and Tilt Circuit: actually select Start (Easy for Tilt Circuit),
  require live gameplay status and advancing in-game timer after swipe,
  then assert pause/resume/library. Steering/sensor effects remain review.

Every scenario still checks focused active/pause/resume flags; Lua checks
library return, and the scoped crash/ANR buffer check runs once. Game-specific
measurements and screenshots are saved in the usual evidence folder. Explicit
timeouts, unavailable gameplay controls, missing colour features and test
assertion failures are not silently converted to PASS. R4 new flows are
host-tested with synthetic adapters; actual device behavior is unverified
until owner runs this command. The expected result if all limits pass is
8 REVIEW, 1 PASS (process-health), zero FAIL/BLOCKED, exit 3. REVIEW remains
intentional for unasserted rules, sensor, touch-target and visual outcomes.

For R4.1, only Snake needs retesting. Preserve the full R4 evidence,
then run:
```sh
python -B tools/qa/device_qa.py --serial "$SERIAL" --verify-staged \
  --version 1.0.1 --only snake --allow-new-runs --fresh-session
```
Expected on successful measured checks: 1 REVIEW (Snake), 1 PASS
(process-health), zero FAIL/BLOCKED, exit 3. Keep R2–R4 evidence separate.
Keep the three replacements unstaged at the existing R1 commit. The R4.1
package verifies the exact preceding R4 bytes before applying. No signing,
rebuilding, reinstalling, checkpoint rewrite, global setting change, data
reset, merge or publication is required. The owner must still review
qualifications and rerun normal CI after committing.

### Fixed QA workspace (R1, retained in R2)

The scripts locate the checkout from their source file, not the current directory or user input. The private, Git-ignored `.sable-qa/` directory is the only CLI-accessible QA filesystem root:

| Entry | Use |
|---|---|
| `apks/` | Signed APK set and checksum/commit receipts, supplied by the owner |
| `actual/` | Fresh device evidence written by the runner |
| `baseline/` | Owner-approved manifest.json and flat PNG reference inventory |
| `visual-results/` | Fresh visual comparison output |

The old `--apk-dir`, `--out`, `--adb`, `--manifest` and `--actual` path options are removed. Paths are fixed, APK version selects names only from the staged file inventory, and manifest screenshot names are exact keys in flat PNG inventories. Symbolic links for the workspace, input directories and files are refused. Keep the workspace owner-controlled and do not point other processes at it while QA runs. This is a local tool, not a sandbox against another process with the same filesystem permissions.

Exit codes: 0 all observed assertions passed with no review cases; 2 failure/blocked; 3 checks ran but human review is outstanding. Never interpret 3 as release approval. A physical-device compatibility blocker (e.g. a moving Canvas can prevent UI Automator from becoming idle) produces BLOCKED or documented key fallback; do not weaken assertions or report a pass for an unreadable hierarchy. A plain screenshot and successful input dispatch are REVIEW, not proof of a legal move, score, or physics. Native game-specific checks include Sudoku, Melons, and the R4 scoped live-gameplay assertions above; other native cases are first-action smoke/evidence, not exhaustive rules or all Cards subgames. Eight bundled Lua titles are covered by list selection, touch-mode swipe, active/pause/resume/library flags; real sensor calibration/fold transitions and outcomes remain review. Console library cases also prove activity launch. The Installer only verifies opening and accessible UI, not network or install behavior.

## Evidence and visual comparison

`DEVICE.json`, `results.json`, `REPORT.md`, PNGs, package-scoped accessible XML, per-state focused-window flag results and scoped crash/ANR lines are saved into a fresh local output folder. Never publish evidence containing private data. UI selectors are based on approved English controls; other locales are not qualified by this runner. `--idle-check` includes actual no-input waiting during Sudoku and Motion 2048; this is in addition to the shared window-flag assertion. Background, folding, physical keyboard and sensor behavior still need targeted acceptance. Do not test other apps.

Visual baseline comparison is optional until the owner approves real device images (the V1 mockups are not pixel goldens). Select **stable** regions, such as static menu/action areas, not random boards, game countdowns or animated canvases. Copy `baseline.example.json` to the fixed local `.sable-qa/baseline/manifest.json`, replace every placeholder and crop with verified coordinates; keep reference PNGs read-only in that same directory, record their SHA-256, and explicitly approve the thresholds. Screenshot names must be simple PNG basenames, not paths; case IDs must be unique and consist of letters, digits, underscores or hyphens (starting with a letter or digit). Prepare the baseline folder yourself; never use a symbolic link. With an actual device run in `.sable-qa/actual/` and no existing visual-results directory, use:

```sh
python -B tools/qa/visual_compare.py
```

It verifies device model, dimensions, baseline SHA-256, crop and bounded thresholds and saves numbered diff images (each result records its associated filename). It never updates a baseline. No physical device or signed APK has been validated by the host tests in this package. A changed crop is a regression candidate, not automatically an app defect. The Melons first-impact marker uses a contrasting red (#FF3657); the on-device test checks the exact rendered colour and movement after a drag and screens the World 1 edge for a broad dark void. These are limited rendering checks, not exact collision validation or proof other worlds have no gaps.
