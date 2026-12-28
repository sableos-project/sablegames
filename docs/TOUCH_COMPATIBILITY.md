# Touch-only phone compatibility — initial remediation

## Source review

Baseline: main at e699e96fd6253245772688e32d05d626dc76af78.

The original implementation had device profiles and a window size policy, but the
shared frame used the screen shape to decide whether to render controls below the
game. A touch-only square or landscape window consequently lost the Sudoku
number pad, Words keyboard and many board/card game actions. Portrait windows
put the entire board in a vertically scrolling column, competing with game
gestures. Some games had no equivalent for specific physical-key commands.

This candidate decouples input mode from window shape and uses a bounded play
area with a separate control panel: stacked on phones, beside the board in wider
landscape windows. Short control panels scroll without scrolling the canvas.
Logical square boards remain square; the aspect-aware Bitter Melons and Gravel
& Gears canvases use the measured bounded area. Tablet content is capped for
readability. The existing keyboard square layout and named keyboard-phone
keymaps remain in place. MainActivity handles size/orientation and keyboard
configuration changes without recreating a run.

Targeted changes include:
- Sudoku number entry, Words keyboard and board/card actions available on
  square and wide touch-only devices.
- Snake and Blocks directional buttons; Blocks hard drop.
- Scaffold shows its touch pad immediately and releases held touch on
  cancellation; its overlays do not intercept gameplay input.
- Grid Runner surge/brake are held touch actions, not keyboard-repeat pulses.
- Tartarus touch pad is placed outside the arena with release-on-cancel.
- Bitter Melons drag sensitivity scales by board size; Look is not discarded
  as though it were a shell tab.
- Gravel & Gears exposes the tilt toggle and Hop.
- Ludo token selection; card-game bidding, Rummy grouping/reordering and
  Bluff selection/clear controls.
- Console uses the same direction/lean and named-key paths for touch, including
  the additional actions used by the eight bundled Lua games.

## Qualification

Source review does not demonstrate on-device play. Unit tests exercise pure
profile and geometry decisions, throttle hold/release, bundled Console action
names and existing keymaps. The Android workflow must build all release flavors
and run its existing unit, lint, security and quality checks. Do not merge or
publish a release until those checks and device acceptance pass.

Suggested device matrix (use the debug variants first; no destructive data reset):

| Device/window | Input | Required checks |
| --- | --- | --- |
| Google Pixel 7, portrait | Touch | All native games and all eight bundled Console games; especially Sudoku entry, Words typing, timed control holds, cards and Ludo |
| Google Pixel 7, landscape | Touch | Canvas fits; controls remain reachable; rotate mid-run and check held input releases |
| Galaxy Z Fold6, cover display | Touch | Narrow layout, touch targets, canvas fit and no lost controls |
| Galaxy Z Fold6, inner display and fold/unfold | Touch | Resize active and paused games between displays; keep state, release held input, no clipping or loss of touch actions |
| Square/resizable window and tablet | Touch | No clipping of the playfield or loss of touch actions; short panel scroll independent of board |
| Titan 2 / Zinwa Q25 / P26 | Hardware keys / trackpad | Existing keymaps, compact bar, pause, continue, settings and game progress intact |
| Touch phone with keyboard attached/detached | Mixed | Configuration changes while a run is open; appropriate controls and no stuck input |

For each scenario, exercise launch, new game, pause, resume, back, end/restart
and all distinct gameplay actions; rotate/resize while a game is active and
while paused. Compare a small phone, a high-density phone and a tablet, not
only raw pixel resolutions. Test at increased font scale as well.

The repository currently disables Android instrumentation tests; this candidate
does not claim automated visual/device validation or add new dependencies.
Imported Lua scripts that require arbitrary letter keys beyond the bundled
game mappings may still need explicit touch action metadata or a generic
virtual keyboard. These remain follow-up qualification items, along with
full visual checks of all game-specific overlays on short windows.

## Slab phone UX V1 — approved D01–D08

The approved touch-first candidate makes compact touchscreen orientation game-specific, using
the actual window size rather than model or pixel resolution. Bitter Melons, Tartarus Breach,
Tilt Circuit, Ramp Rush and the long-hand card games request landscape; other games request
portrait on compact touch windows. Expanded windows and keyboard phones remain flexible.
Android's resizable-window policy may override the request; the layout follows actual constraints.
Physical-keyboard detection is fixed for an activity's lifetime so connecting a keyboard does
not displace the active run. Fold/unfold uses the existing configuration handling.

The shared touch frame uses a bounded, clipped canvas, compact semantic HUD and action rows.
It removes the fixed generic side column and permanent keyboard instructions. Scrollable
controls do not scroll the board. Fixed boards retain geometry; the aspect-aware cameras
for Melons, Gravel & Gears, Grid Runner, Tartarus, Tilt Racer, Tilt Circuit, Sky Roll and
Ramp Rush use the available viewport. Motion titles have no generic arrows. Motion calibration,
sensitivity, touch fallback and game-specific actions are in the Console pause/options menus.
The built-in Ball Maze and Tilt Circuit menus accept direct named touch actions.

Sudoku pencil marks are separate from the answer board. Tap Notes and a digit to toggle a
candidate in an empty non-clue cell; on physical keyboards, Right Shift or Ctrl plus a
number/key-layer digit toggles the candidate directly. Erase clears the selected cell's
candidates or answer. Undo restores both board and candidate snapshots. A committed digit
clears the notes in that cell; starting a new puzzle clears all notes.

### Qualification checklist

- Pixel 7: launch every APK, verify intended orientation, status, canvas bounds and controls.
- Fold 6: cover and expanded display, unfold/refold in a running game, rotate while paused,
  verify insets and state. When the platform ignores an orientation request, controls must
  remain accessible.
- Titan 2/Q25/P26: verify existing key mappings, square layouts and physical Sudoku modifier
  chords (normal digits, Alt layer, repeated modifier press, note toggles and Undo).
- Console: all eight tilt titles, screen-relative direction in both landscape directions,
  sensorless touch fallback, calibration, pause, restart, menu settings, resize while active.
- Real-time controls: simultaneous movement/fire or jump; cancellation/background release;
  explicit hard drop, pedal/brake, camera look, boost and all reactor powers.
- Touch puzzles and cards: actual legal moves, direct notes/flags/card selection, long-hand
  horizontal scroll, action visibility, keyboard-free instructions, restart and exit.
- Preserve existing Android, security, and Sonar gates. Physical validation and any outstanding
  UI refinements are required before merge; a static source review is not a device test.

## D09–D16 — consolidated physical QA candidate

- D09: The existing gameplay-window controller now requests KEEP_SCREEN_ON independently of
  keyboard/touch mode while the activity is resumed and the shell/Console play session is active;
  pause, menu departure and background lifecycle release it. No wake lock or device setting is used.
- D10/D11: Bitter Melons uses the predicted first contact with the loaded melon radius and the
  current obstacles/fans, samples through the endpoint (with distinct stage-edge/time-limit cases),
  fits the aim viewport and shows a high-contrast endpoint; the background covers both axes while
  retaining the ground alignment. Look/intro and flight-camera behavior are retained. Prediction is
  approximate and does not simulate later bounces or moving obstacles' future positions.
- D12: Sudoku opts into a fixed touch control panel for all nine digits, Notes ON/OFF, Undo and Erase;
  a wide window uses one digit row. Physical modifiers continue to toggle candidates. Other games'
  scrolling control panels remain unchanged. Pixel 7 acceptance is required.
- D13–D16: See [physical QA automation](../tools/qa/README.md) for the Mac-host ADB runner, eight
  bundled titles, evidence and visual regression comparator. Game interactions can alter test scores;
  no app data is cleared. These checks are not a substitute for actual sensor, foldable, multi-touch,
  key hardware or visual review. The runner intentionally distinguishes PASS, REVIEW, FAIL and BLOCKED.

No CI, signing, manifest or dependency configuration is modified by this candidate. Do not merge or
publish until actual Android compilation, existing CI/security/quality gates and physical acceptance.
