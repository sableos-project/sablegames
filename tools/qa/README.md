# Sable Games D09–D16 R1 — physical-device automation

Run on the owner's Mac, against a connected, unlocked English-language **Pixel 7** in normal touch mode. This first runner is a touch-device candidate, not a validated keyboard/foldable hardware harness. It uses ADB and UI Automator without changing production permissions or Android instrumentation. Screenshots, accessible hierarchies and observed assertions are real when executed against a physical device. Host tests use synthetic device fixtures only.

## Setup and run

1. Use a local Python 3.10+ venv (`python3 -m venv ~/.venvs/sable-qa`; `source ~/.venvs/sable-qa/bin/activate`; `python -m pip install Pillow`). Pillow is only a host dependency (Bitter Melons colour/edge checks and visual comparison). No Android dependency is added.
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

The runner exclusively creates `.sable-qa/actual` for device evidence. It refuses to overwrite any existing directory, file or symlink. Before another run, move the existing evidence (and `.sable-qa/visual-results`, if present) to a fresh archive location of your choice using the shell, then omit `--only` to run the entire catalog. `--fresh-session` explicitly allows force-stop of the selected Sable apps to return to title/library (unsaved in-memory runs may be lost). QA game actions may update game scores/progress. Use a test device/owner-approved test sessions only. No uninstall, `pm clear`, forced downgrades, storage deletion, system-setting writes, arbitrary app taps or installer purchase/install/remove actions. To use APKs already installed, omit `--install-staged` (the owner must then verify they are the exact candidate).

### Fixed QA workspace (R1)

The scripts locate the checkout from their source file, not the current directory or user input. The private, Git-ignored `.sable-qa/` directory is the only CLI-accessible QA filesystem root:

| Entry | Use |
|---|---|
| `apks/` | Signed APK set and checksum/commit receipts, supplied by the owner |
| `actual/` | Fresh device evidence written by the runner |
| `baseline/` | Owner-approved manifest.json and flat PNG reference inventory |
| `visual-results/` | Fresh visual comparison output |

The old `--apk-dir`, `--out`, `--adb`, `--manifest` and `--actual` path options are removed. Paths are fixed, APK version selects names only from the staged file inventory, and manifest screenshot names are exact keys in flat PNG inventories. Symbolic links for the workspace, input directories and files are refused. Keep the workspace owner-controlled and do not point other processes at it while QA runs. This is a local tool, not a sandbox against another process with the same filesystem permissions.

Exit codes: 0 all observed assertions passed with no review cases; 2 failure/blocked; 3 checks ran but human review is outstanding. Never interpret 3 as release approval. A physical-device compatibility blocker (e.g. a moving Canvas can prevent UI Automator from becoming idle) produces BLOCKED or documented key fallback; do not weaken assertions or report a pass for an unreadable hierarchy. A plain screenshot and successful input dispatch are REVIEW, not proof of a legal move, score, or physics. Other than Sudoku and limited Melons image checks, native game-specific checks are first-action smoke/evidence, not exhaustive rules or all Cards subgames. Eight bundled Lua titles are covered by list selection, touch-mode swipe, active/pause/resume/library flags; real sensor calibration/fold transitions and outcomes remain review. Console library cases also prove activity launch. The Installer only verifies opening and accessible UI, not network or install behavior.

## Evidence and visual comparison

`DEVICE.json`, `results.json`, `REPORT.md`, PNGs, package-scoped accessible XML, per-state focused-window flag results and scoped crash/ANR lines are saved into a fresh local output folder. Never publish evidence containing private data. UI selectors are based on approved English controls; other locales are not qualified by this runner. `--idle-check` includes actual no-input waiting during Sudoku and Motion 2048; this is in addition to the shared window-flag assertion. Background, folding, physical keyboard and sensor behavior still need targeted acceptance. Do not test other apps.

Visual baseline comparison is optional until the owner approves real device images (the V1 mockups are not pixel goldens). Select **stable** regions, such as static menu/action areas, not random boards, game countdowns or animated canvases. Copy `baseline.example.json` to the fixed local `.sable-qa/baseline/manifest.json`, replace every placeholder and crop with verified coordinates; keep reference PNGs read-only in that same directory, record their SHA-256, and explicitly approve the thresholds. Screenshot names must be simple PNG basenames, not paths; case IDs must be unique and consist of letters, digits, underscores or hyphens (starting with a letter or digit). Prepare the baseline folder yourself; never use a symbolic link. With an actual device run in `.sable-qa/actual/` and no existing visual-results directory, use:

```sh
python -B tools/qa/visual_compare.py
```

It verifies device model, dimensions, baseline SHA-256, crop and bounded thresholds and saves numbered diff images (each result records its associated filename). It never updates a baseline. No physical device or signed APK has been validated by the host tests in this package. A changed crop is a regression candidate, not automatically an app defect. The Melons first-impact marker uses a contrasting red (#FF3657); the on-device test checks the exact rendered colour and movement after a drag and screens the World 1 edge for a broad dark void. These are limited rendering checks, not exact collision validation or proof other worlds have no gaps.
