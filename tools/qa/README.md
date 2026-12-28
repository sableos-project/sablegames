# Sable Games D09–D16 — physical-device automation

Run on the owner's Mac, against a connected, unlocked English-language **Pixel 7** in normal touch mode. This first runner is a touch-device candidate, not a validated keyboard/foldable hardware harness. It uses ADB and UI Automator without changing production permissions or Android instrumentation. Screenshots, accessible hierarchies and observed assertions are real when executed against a physical device. Host tests use synthetic device fixtures only.

## Setup and run

1. Use a local Python 3.10+ venv (`python3 -m venv ~/.venvs/sable-qa`; `source ~/.venvs/sable-qa/bin/activate`; `python -m pip install Pillow`). Pillow is only a host dependency (Bitter Melons colour/edge checks and visual comparison). No Android dependency is added.
2. Run `python -B -m unittest discover -s tools/qa -p 'test_*.py' -v`.
3. Connect Pixel 7 and unlock it. Confirm the intended serial with `adb devices -l`. Keep other apps/background dialogs out of the foreground. If using `--idle-check`, turn off developer Stay awake and set your normal screen timeout to 1–120 s before the test (runner never changes settings). Do not interact while the suite runs.
4. Build signed v1.0.1 QA APKs using the existing local signing script, in a fresh `SABLEGAMES_RELEASE_DIR`. The script requires tracked changes committed. The runner checks all 20 checksum records and SOURCE_COMMIT against local HEAD before installing, and uses `adb install -r` for selected flavors. No release is published.
5. Run the two highest-priority apps and Console first (one command, all eight titles):

```sh
python -B tools/qa/device_qa.py --serial YOUR_PIXEL_7_SERIAL \
  --apk-dir "$SABLEGAMES_RELEASE_DIR" --version 1.0.1 \
  --out "$HOME/Downloads/sable-qa-priority-$(date +%Y%m%d-%H%M%S)" \
  --only sudoku --only melons --only console \
  --allow-new-runs --fresh-session --idle-check
```

Then run the entire catalog, omitting `--only` and using a **different** output directory. `--fresh-session` explicitly allows force-stop of the selected Sable apps to return to title/library (unsaved in-memory runs may be lost). QA game actions may update game scores/progress. Use a test device/owner-approved test sessions only. No uninstall, `pm clear`, forced downgrades, storage deletion, system-setting writes, arbitrary app taps or installer purchase/install/remove actions. To use APKs already installed, omit `--apk-dir` (the owner must then verify they are the exact candidate).

Exit codes: 0 all observed assertions passed with no review cases; 2 failure/blocked; 3 checks ran but human review is outstanding. Never interpret 3 as release approval. A physical-device compatibility blocker (e.g. a moving Canvas can prevent UI Automator from becoming idle) produces BLOCKED or documented key fallback; do not weaken assertions or report a pass for an unreadable hierarchy. A plain screenshot and successful input dispatch are REVIEW, not proof of a legal move, score, or physics. Other than Sudoku and limited Melons image checks, native game-specific checks are first-action smoke/evidence, not exhaustive rules or all Cards subgames. Eight bundled Lua titles are covered by list selection, touch-mode swipe, active/pause/resume/library flags; real sensor calibration/fold transitions and outcomes remain review. Console library cases also prove activity launch. The Installer only verifies opening and accessible UI, not network or install behavior.

## Evidence and visual comparison

`DEVICE.json`, `results.json`, `REPORT.md`, PNGs, package-scoped accessible XML, per-state focused-window flag results and scoped crash/ANR lines are saved into a fresh local output folder. Never publish evidence containing private data. UI selectors are based on approved English controls; other locales are not qualified by this runner. `--idle-check` includes actual no-input waiting during Sudoku and Motion 2048; this is in addition to the shared window-flag assertion. Background, folding, physical keyboard and sensor behavior still need targeted acceptance. Do not test other apps.

Visual baseline comparison is optional until the owner approves real device images (the V1 mockups are not pixel goldens). Select **stable** regions, such as static menu/action areas, not random boards, game countdowns or animated canvases. Copy `baseline.example.json` to a separate approval folder, replace every placeholder and crop with verified coordinates; keep reference PNGs read-only, record their SHA-256, and explicitly approve the thresholds. Use:

```sh
python -B tools/qa/visual_compare.py --manifest /path/to/approved/manifest.json \
  --actual /path/to/qa-evidence --out /path/to/new/visual-results
```

It verifies device model, dimensions, baseline SHA-256, crop and bounded thresholds and saves actual diff images. It never updates a baseline. No physical device or signed APK has been validated by the host tests in this package. A changed crop is a regression candidate, not automatically an app defect. The Melons first-impact marker uses a contrasting red (#FF3657); the on-device test checks the exact rendered colour and movement after a drag and screens the World 1 edge for a broad dark void. These are limited rendering checks, not exact collision validation or proof other worlds have no gaps.
