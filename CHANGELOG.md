# Changelog

All notable changes to this project are documented here. Format loosely
follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/); versioning
follows [SemVer](https://semver.org/). Since 1.0.0 the public API is stable:
breaking changes bump the MAJOR version. Before 1.0.0 (major version zero), a
MINOR bump could include breaking changes.

No tags existed before this file was added (2026-07-28) despite `pyproject.toml`
carrying a `version` field since `e5c1fa6` — the four releases below were cut
retroactively from git history at that point, grouped by what actually shipped
together rather than reconstructing a commit-by-commit rationale for every
change. Anything before `e5c1fa6` (the commit that first introduced
`pyproject.toml` itself) isn't versioned at all; see `git log` for that era.

## [Unreleased]

### Added

- `GameAudio.play_clip(path, loops=0)`: streams a one-shot sound on the music stream at the SFX volume, for
  effects too long to decode up front (#139).

### Fixed

- The splash clip follows the SFX volume (master × SFX), not the music volume: SFX 0 silences it and music 0
  doesn't; a change applies while it plays (#139). An `ImageSequenceMedia` audio manager with `play_clip()`
  gets that; one with only `play_music()` is called as before.

### Development

- `docs/STANDARDS.md` has a User interface section: one panel and one selected look, text contrast,
  one main action per screen, where Back goes, and what asks first.

## [2.1.0] — 2026-12-27

Session log files and a crash report, the shared `Odometer`, hover text colors and Android store
support. Chokepoint, Highrise and The Hunted pass their full suites and mypy against this release.
Logic Games (1 test) needs translations of the two new notice keys (see Changed). Standoff (11 store
tests) needs its Android upload and platform listed in `store.yaml`, now that the store tool reads
`android.yml`; its bump PR also drops the `EXTRA_PLATFORMS` workaround and that workaround's tests.
mypy is clean in all five.

### Added

- Session log files and a crash report (#131, ADR 0015): `pygamine.app.logs` (also `from pygamine import logs`).
  `setup(game, version)` sends the root logger (INFO and up) to one file per session (the newest 10 are kept; `logs/`
  from source, the user data folder when packaged, the browser console on the web), logs uncaught exceptions on any
  thread (with a message box for the main thread), and writes native crashes with `faulthandler`. Also `log_path`, `logs_folder`,
  `open_logs_folder`, `can_open_logs_folder`, `previous_session_crashed`, `end_session` and `run_guarded` (runs the
  entry point so a windowed PyInstaller build shows one crash dialog).
- After a session that did not end normally, `Application` shows the `notice.last_session_crashed` notice on the next
  start (`notice.last_session_crashed_no_button`, without "Settings > Logs", where the folder can't be opened). It writes the end line in `exit()` and when the loop of `run()`/`run_async()` returns, and logs the window
  and screen size when the loop starts. Without `logs.setup()` no file is written and no notice shows.
- `Odometer` (`pygamine.ui_widgets.odometer`, also `from pygamine import Odometer`): a rolling-digit number display, shared by Highrise (cash) and Chokepoint (money). Only the characters that change roll, in the direction of the change; it is clipped to the plate, scaled down when too wide, and takes `set_color` and a draw `offset` (a sliding HUD). Time is passed in, so it needs no real waiting.
- `TextObject(hover_color=...)`, `TextObject.set_hover_color` and the panels.yaml `text` option `hover_color`:
  the text color while the parent button shows its hover face (mouse over it or keyboard focus). The default is
  no hover color: nothing changes for existing labels.
- `StateObject.highlighted` and `HoverableStateObject.hovered`: public read-only flags for what the button's
  hover face is drawn for.
- The store tool supports an Android channel (#124): `CHANNEL_PLATFORMS` maps the butler channel `android` to the
  platform `Android`, and the butler channels, the itch.io game and the `github_release_files` check are now read
  from every workflow of the same repo that the release workflow calls (`uses: ./.github/workflows/x.yml`, followed
  to any depth), not only from `StoreConfig.release_workflow`. A called file that doesn't exist is reported as a
  problem. A game with one workflow is unchanged. The drift check needs no change: it already shows `Android` as is.
  `release_channels` takes the repo root as a second argument.

### Changed

- `Notice.TEXT_KEYS` also lists `notice.last_session_crashed` and `notice.last_session_crashed_no_button`. A game whose tests require a translation of every
  engine key adds it in the bump PR.

## [2.0.0] — 2026-12-10

Major version: it removes public names (see Removed); since 1.0.0, breaking changes bump the MAJOR version.
Also window-size fixes and slider drawing fixes. The Hunted and Logic Games pass their full suites and mypy against
this release. Chokepoint (6 tests) and Highrise (5 tests) fail only in their test setup: its `set_mode((1, 1))`
makes the screen size read as about 1x1, so since #113 every saved or picked window size counts as too big for it
(and an unpicked size is no longer saved). Their bump PRs fake a real screen size in those tests, along with the
renames below. The games themselves are unaffected.

### Removed

Each removal is a breaking change for code that used the name; the games switch in the PR that bumps them.

- `PanelLoaderExt` (#114): `PanelLoader` now has its behavior (`object_templates`, template chains, layout groups); `panels/panel_loader_ext.py` is gone. Migration: use `PanelLoader`.
- `Application._window_mode` and `Application._is_fullscreen` (#115). Migration: `_window_mode` -> `window_mode`; `_is_fullscreen` -> `display.is_fullscreen` (on the web, `window_mode == "fullscreen"` is the browser's state).
- **Security:** `PickleCodec` (#116). Unpickling bytes from a peer lets that peer run any code on this machine. Migration: `JSONCodec` or `TypedJSONCodec`.
- `pygamine/util/utils.py` (#117): `MouseInteractive` and `Anchorable` (with `ANCHORS` and `resolve_size`) moved to `pygamine/ui_widgets/mouse_interactive.py` and `pygamine/ui_widgets/anchorable.py`. `from pygamine import Anchorable, MouseInteractive, resolve_size` still works; only direct `pygamine.util.utils` imports break.
- `MonoBehaviour` (#118): it had only empty methods. Migration: subclass `Behaviour` (or `Component`) and define the methods you need.

### Changed

- `Anchorable`'s docstring no longer calls the `"CENTER"` position tokens "legacy": they are a supported form (#117).

### Fixed

- `Slider` no longer shows gaps between the fill and the round head, or fill sticking out of the head near 0. The fill is the track's own shape cut off straight at the head's center, and the head covers the cut (a full slider is filled to the end). A custom `handle_size` shorter than the track leaves the cut visible above and below the head. The head is now placed on a whole pixel and moves exactly one pixel per pointer pixel; it can sit up to half a pixel off the exact value position.
- Going from fullscreen to windowed centers the window on its monitor. After borderless it landed at the screen's top-left corner with its title bar off the screen (#111).
- A saved window size that doesn't fit the screen (the `WINDOW_MARGIN` rule) is no longer used: the window opens at the automatic size, with its title bar on the screen. `resolution` and `available_resolutions()` report the size really used, on every path (start, fullscreen to windowed, resolution picker). The saved size stays saved: `window_settings()` writes the player's own pick (and no `window_size` at all when they never picked one, so the automatic size isn't frozen on a bigger screen later), and the pick is used again on a bigger screen (#113).

## [1.1.0] — 2026-12-07

Web builds, shared store and devlog tools, an exact frame cap, streamed music and better debug tools.
Highrise and Logic Games pass their full suites against this release, Chokepoint and The Hunted all but one
test each, whose fakes need an update (noted below); mypy is clean in all four.

### Added

- `Application.set_fps_limit(n | None)` and `fps_limit`: change the frame cap while the game runs (None = no cap; 0, negatives, floats raise; the constructor's `fps` is the start cap, validated the same way, 0 still meaning no cap). `Application.fps` is the measured FPS from `frame_stats`, available outside debug mode. `Application.refresh_rate()` is the refresh rate of the display the window is on (None when unknown), read fresh each call. `Application.set_vsync(bool) -> bool` returns whether VSync is active; for now it is always False because pygame-ce's `vsync` flag only works for the first window (measurements in ADR 0013; real VSync is #104). The cap is held by the new `pygamine.app.pacing.FramePacer` (sleep, then spin the last 1.5 ms): exact at 144 and 165 where `Clock.tick` runs at about 152 and `tick_busy_loop` at 167 fps. The web keeps its old pacing and ignores all of this (#25).
- Debug borders on F2, separate from F1 (#103, ADR 0014): `Application` outlines the active objects of the current panel (it reads the game's `self.panel_manager`; children included) and highlights the one under the mouse with its name, position and size, drawn over the game and under the cursor, free while off. A game overrides the new `Application.draw_debug_borders()` to outline its world sprites, with `Debug.draw_rect()`, `draw_circle()` and `draw_label()`. Each object is outlined once (children that are panel entries too are not repeated), hidden tooltips are skipped, and a `ScrollingPanel` exposes its content through `debug_objects()` (clipped to the viewport). `draw_rect()`/`draw_circle()` draw no label for a shape outside the surface. New helpers: `PanelManager.current_objects()`, `GameObjectDict.items()`, `GameObject.children`, `pygamine_version()`.
- The F1 panel got more lines (#103): work time per frame without the wait for the cap (average and worst, `FrameStats.begin_work()`/`end_work()`, `work_average_ms`), FPS limit and screen refresh rate, window mode and size, canvas size, current panel, object under the mouse, game and pygamine versions, and the lines of the new `Application.debug_lines()` hook for a game's own numbers (an entry with newlines becomes several lines). `DebugPanel` keeps the rendered panel while the text is the same and refreshes the timing every 0.25 s. `draw_debug()` overrides work as before. In the browser F1 no longer opens the browser's help page over the game.
- F1 debug overlay shows FPS, average and worst frame time over the last second for every game, top-right, drawn by `Application` after the game's own `draw_debug()` (#98). The numbers come from `Application.frame_stats` (`pygamine.app.debug.FrameStats`). `Debug.get_font(name, size, system=False)` returns a font created once and cached, so a game's `draw_debug()` no longer has to build one (e.g. `SysFont`) every frame; `Debug.draw()` and the games' own info panels work unchanged. README note: the NVIDIA/Steam overlay FPS counter shows N/A for pygame-ce desktop games.
- `pygamine.devtools.web_smoke` (`python -m pygamine.devtools.web_smoke`) and the reusable workflow `.github/workflows/web-smoke.yml`: start a built web bundle in headless Chrome, click "CLICK TO PLAY" and wait until the game reports it is running. It fails on the loader's error text ("could not start", "DOWNLOAD FAILED"), on a Python traceback in the console and on a timeout (exit code 1), and writes `console.log` and `screenshot.png` to `--out`. Standard library only (Chrome's DevTools protocol over a small WebSocket client); needs Chrome or Chromium and the network (pygbag's CDN). `pygamine.web.announce_running()` is the "game is up" signal: `Application` calls it once after its first frame on the web, setting `window.pygamineRunning` and printing `pygamine: running`. The workflow is not meant as a required check (ADR 0012). Games wire it in their own PRs (#91). Tests that fake the browser by patching only `pygamine.web.is_web` and run a frame now also need a fake `platform.window` (The Hunted's `test_the_browser_build_shows_no_private_window_notice`).
- `Mouse.set_cursors()`, `set_cursor_state()` and `cursor_state`: named hardware cursor states (image + hotspot in design pixels), scaled nearest-neighbor with the window and rebuilt when `Mouse.scale` changes, with `integer_scale` and `native_size` options. `software=None` picks the hardware cursor on the web too (#92): scaled by the canvas's displayed size (`pygamine.web.canvas_display_ratio()`, re-read twice a second), clamped to 128 px per side (Chrome ignores larger ones), and falling back to a software cursor drawn by `Mouse.draw()` if the browser refuses it or with `software=True`. `Mouse.set_cursor_image()` is unchanged (#87). `Mouse.set_cursor_visible()` is an instance method (as before) and now also hides the software state.
- `pygamine.storage_available()` (from `pygamine.web`) and `pygamine.wrap_text()` (from `pygamine.util.text_wrap`): the two helpers the games each copied. `wrap_text(font, text, width, max_lines=None, *, break_words=False)` replaces the notice's own wrapper, which now uses it with `break_words=True` (#82).
- `pygamine.devtools.devlog_index` (`python -m ... gen|check`), `devlog_index_testing.DevlogIndexChecks` and the shared codespell word list `devtools/codespell-en-us.txt`: the devlog index script, its test and `.codespell-en-us.txt`, which every game copied, now live once; output is unchanged. See ADR 0010 for how a game adopts them (#79).
- `pygamine.devtools.store` and `pygamine.devtools.store_drift`: the itch.io store tools every game kept its own copy of (`scripts/gen_store.py`, `scripts/check_store_drift.py`). `python -m pygamine.devtools.store gen|check|drift` renders `docs/store/description.html` and `CHECKLIST.md` from `docs/store/store.yaml`, checks it against the repo (version, release workflow channels, languages, files) and compares it with the public page; the output is unchanged (byte-identical on all four games). A `StoreConfig` holds what could differ (store folder, output folder, release workflow, pyproject, language folder or an explicit language list, generator name), defaulting to the games' layout. `pygamine.devtools.store_testing` has the shared tests as base classes (`StoreChecks`, `StoreDriftChecks`) for a game's `test_store.py` and `test_store_drift.py`. The weekly drift check is the reusable workflow `.github/workflows/store-drift.yml` (`workflow_call` only; the input `pygamine-ref` pins the tools), which opens, updates or closes one issue. No workflow edits the itch.io page (no API, no login secret in CI). Games adopt it in their own PRs (#78, #60, ADR 0009).
- `pygamine.devtools.web_build`: the browser (pygbag) build every game kept its own drifting copy of, as one module plus one loader template (`devtools/web_template.tmpl`, package data). A game's `scripts/build_web.py` becomes a `WebBuildConfig` (name, display name, logo image or title text, icon, screen size, loader colors, folders and files to copy, assets to leave out, extra pure-Python packages) and a call to `main(CONFIG, ROOT)`, with `--stage-only` and `--check-limits`. It stages the game, vendors PyYAML (and any extra package) with its license text in pygamine's `licenses/`, fills the template, runs the one pinned pygbag (`PYGBAG_VERSION`) as a separate `run_pygbag` step, and checks the result against itch.io's HTML5 limits (`check_itch_limits`). The shared template sets `outline: none` on the canvas (no Chrome focus ring). Games adopt it in their own PRs; `web/main.py` stays in each game (#77, ADR 0008).
- `antialias: bool = True` on `PillStyle` (the notice and F11 pill) and `VersionLabelStyle`: `False` renders hard-edged, pixel-crisp text (only the text color and the background, no blended edge pixels) for pixel-art games. The default is unchanged. `PillStyle` is now exported from the `pygamine` top level (#74).
- `Application(window_icon=Path(...))` sets the window and taskbar icon after the Windows DPI call and before the first `set_mode()`, so games no longer call the private `_set_windows_dpi_aware()` themselves. A missing or unreadable file logs a warning and keeps the default icon; the web skips it (pygbag uses the favicon). A relative path resolves against the current working directory, so pass an absolute one, e.g. from `resource_path(...)`. Default `None` changes nothing.
- Version label: `Application.version_label` (`VersionLabel`), small low-contrast text in the bottom-right corner, off by default; a game enables it and draws it in its menus. The text comes from `game_version()`: `v1.1.0` in a packaged build or the web, `v1.1.0-dev` from source, read from the game's `pyproject.toml` (its PyInstaller spec and web stage must bundle it). `paths.is_packaged()` is now public. See ADR 0007.
- Web (pygbag) build support: `Application.run_async()` (the same frame as `run()`, yielding to asyncio after each one), `ALPHA_BLIT` (SDL2 alpha blend on emscripten, where the default blit is about 6x slower; used by `SpriteRenderer2D` and `Camera.draw`), and `SaveStore` keeping its data in the browser's `localStorage` on emscripten. Desktop behavior is unchanged.
- `user_data_dir(game)` returns the per-user data folder (`%APPDATA%\VectorViolet\<game>` on Windows, `~/Library/Application Support/VectorViolet/<game>` on macOS, `$XDG_DATA_HOME` or `~/.local/share`, plus `/VectorViolet/<game>`, on Linux; `vendor=` changes the `VectorViolet` part), so saves and databases survive installs in read-only places. `SaveStore` and `Database` now also accept a `Path` as `directory`; their cwd-relative defaults are unchanged (the engine doesn't know the game's name), so games pass it explicitly, e.g. `SaveStore("save", directory=user_data_dir("game") / "saves")` (#44). On the web `user_data_dir` returns `Path(".")`, so with the `/ "saves"` suffix `SaveStore` keeps its existing `pygamine:saves/...` `localStorage` keys (without it, existing web saves would look missing); `Database` has no persistence there. Old saves are not migrated.
- `packaged_data_dir(game, sub)` returns `user_data_dir(game) / sub` in a packaged (PyInstaller, `sys._MEIPASS`) build and `None` from source and on the web, so games pass it as the store's `directory` instead of each keeping its own copy of the rule (#53). Source runs keep the stores' cwd-relative defaults. `SaveStore` and `Database` keep their `directory` default, so pass `directory=` only when the helper returns a path. `user_data_dir`'s no-home-folder fallback changes in a packaged build: instead of the cwd-relative `userdata/<game>` (inside the bundle) it uses `userdata/<game>` next to the executable (next to the `.app` on macOS), and raises `RuntimeError` if `sys.executable` is empty; a relative `APPDATA` is now ignored like an unset one.
- `pygamine.web`: the browser helpers every game kept its own copy of (`is_web`, `open_in_new_tab`, `is_fullscreen`, `toggle_fullscreen`, and the focus helpers `watch_focus`, `take_focus_loss`, `is_page_focused`), plus `watch_fullscreen()`, `set_fullscreen(on)`, `take_fullscreen_change()` and `take_fullscreen_failure()`, testable with a fake pygbag `platform.window`. Browser fullscreen is a request the browser answers later (or refuses): a page script, installed once at startup by `Application`, catches a refusal, latches fullscreen changes and blocks the browser's own F11. On the web `Application.cycle_window_mode()` (F11) asks for fullscreen instead of cycling window modes, and so do `set_fullscreen()`, `set_windowed()` and `set_window_mode("fullscreen"|"windowed")`; `window_mode` and `_is_fullscreen` report the requested mode at once and the browser's real state once the request settles (a browser change, a refusal or 2 s), and a call while one is pending is ignored. Not available on the web: `"borderless"` raises `ValueError`, and `restore_window_settings()` / `reset_window_settings()` do nothing. Desktop behavior is unchanged. Games can drop the helpers they duplicated in their own `util/web.py` (keeping game-specific ones such as highrise's `storage_available` and `show_notice`) and their `cycle_window_mode` overrides; on the web, an override that skips `super()` keeps its own behavior and gets no label (#58, ADR 0006).
- After F11 a small label names the new window mode: a dark rounded pill with white text near the bottom center, shown 1.5 s, then faded out over 0.3 s; F11 again restarts it. It runs on real time and is drawn last, so it also shows while a game is paused. It is shown by the F11 handler only (not by other `cycle_window_mode()` calls): on desktop when the mode really changed, on the web once the browser has really switched. The text is the localization key `window_mode.<mode>` (`window_mode.fullscreen`, `.windowed`, `.borderless`; the list is `ModeLabel.TEXT_KEYS`, so a game's "unused key" test can whitelist them) with an English fallback ("Fullscreen", "Windowed", "Borderless"), so a game gets the label without language-file changes. Turn it off with `app.mode_label.enabled = False`; restyle it (font, colors, margin, timing) by assigning a `ModeLabelStyle` to `app.mode_label.style` (#58).
- A shared fading notice at the bottom center: `app.notice.show(key, fallback, *, hold_ms=6000)` shows localized text (English `fallback` when the game has no key) in the same dark pill as the F11 label, wrapped to at most two lines, held 6 s and faded over 0.5 s, on real time and drawn last (so it shows while paused). It shares one slot with the F11 label (`app.notice_slot`): the newest message replaces the current one. `ModeLabel`, `ModeLabelStyle` and `app.mode_label` work as before; restyle both with `notice_slot.style` (a `PillStyle`). On the web the engine shows `notice.private_window` ("Progress is saved in this browser. Private windows don't keep it.") on the first frame, once per page load, always (private windows can't be detected; ADR 0006); `Application(private_window_notice=False)` turns it off, and `Notice.TEXT_KEYS` lists the engine's keys for a game's "unused key" test (#63).
- `Camera` pan settings at runtime, plus right-button drag panning (#24). New properties: `edge_scroll_enabled` (default `True`) and `speed` (the constructor's edge-scroll speed, default `CAMERA_SPEED`), `drag_pan_enabled` (default `False`: the engine default is off, games turn it on) and `drag_pan_sensitivity` (default `DRAG_SENSITIVITY`, 1.0; the map moves that many screen px per cursor px, so at 1.0 the grabbed world point stays under the cursor at any zoom), plus the read-only `is_dragging` and `last_right_release_was_drag`. With drag panning on, `Camera.handle_event` pans while the right button is held and dragged, clamped like other scrolling; a drag starts once the cursor is `DRAG_THRESHOLD` (6) px from the press point, so a game reads `last_right_release_was_drag` on a right-button release to keep plain right-click for its own actions. A press or drag whose release never arrives ends on the next motion event that reports the right button up, or on window focus loss (the release flag stays as it was), and edge scrolling pauses while dragging. Defaults leave behavior unchanged. The "at least one pan mode on" rule is the game's.

### Fixed

- `GameAudio.play_music(path, loops=n)` played one time too many in the browser: pygbag's own `mixer.music` player counts extra repeats, so `loops` is now passed on unchanged there and only translated to total plays on desktop pygame. `loops=0` and `-1` were not affected (#100).
- `GameAudio.play_music()` with a missing file raises `FileNotFoundError` in the browser too, leaving the current music playing: pygbag's `mixer.music.load()` stops the current track and treats a path that is not a file as a URL, so it raised nothing. The file is now checked before `load()` on every platform (#100).
- `python -m pygamine.devtools.devlog_index gen` writes the marker a game without `scripts/gen_devlog_index.py` already has: with no generator given (command line or `DevlogIndexConfig`), the name defaults to the script if it exists under the root and to that module command if not, so the short command works and `DevlogIndexChecks` needs no generator string. A root that keeps the script is unchanged; `--generator` and `generator=` still win (#88).
- The web stage leaves `pygamine/devtools/` out (build and test tools, `*_testing.py` modules that import pytest, the loader template, the word list): the game never loads it and it counted toward itch.io's file limit (#88).
- The engine imports and runs without PyYAML again: `pygamine.util.localization` imported `yaml` at the top, so every `Application` (through the shared notice) needed it, which broke web builds that ship without it. It now imports `yaml` inside `Localization.load()`, the only place that reads YAML (#72, [PR 73](https://github.com/vectorviolet/pygamine/pull/73)).
- `PanelLoaderExt` resolves `object_templates` chains of any depth: a template that itself has `extends: other` now keeps `other`'s keys (grandparent -> parent -> object, each level's keys winning, merged one level at a time as before). Before, the object's `extends` replaced the template's, so the grandparent's keys were silently dropped (highrise's red and green menu buttons lost their hover image). A cycle raises `ValueError` naming the chain; an unknown template anywhere in a chain raises `KeyError` as before (#46, [PR 61](https://github.com/vectorviolet/pygamine/pull/61)).

### Changed

- `Application` frame cap: `Clock.tick(fps)` is replaced by `FramePacer`, so the cap is exact. At 165 the old call ran about 152 fps, now it runs 165 (about 8.5% more frames a second); at 144 it was about 153, at 60 it was 60.3. A game that moves things a fixed step per frame (not by elapsed time) runs that much faster at the same cap. `clock.get_rawtime()` now includes the wait for the cap (the old `tick()` slept inside it, so it excluded it); `get_time()` and `get_fps()` are as before (#25).
- `GameObject` dispatch (`update`, `draw`, `handle_event`, `on_enable`/`on_disable` to components) resolves once per method name which components define the method and which are `Behaviour`s, and reuses that until `add_component()` changes the set, instead of `isinstance` and a failing `getattr` per component per call: about 30% less time for 90 objects with a `SpriteRenderer2D` (0.061 to 0.043 ms per frame), same call order, `enabled` and the method itself still looked up on every call, so patching a method later is seen (#98). A method added to a component that did not define it is seen only after the next `add_component()`; a component added from inside a dispatched call takes part from the next dispatch on (before, that raised `RuntimeError: dictionary changed size`).
- `DevlogIndexConfig.generator` is now `str | None` (default `None`); the resolved name is the new property `generator_text`, so read that instead of `generator`. `DevlogIndexConfig` also resolves `root` to an absolute path, and `begin_marker()` and `updated_readme(begin=...)` now take the marker or generator name explicitly instead of defaulting to the script's. No game reads `.generator` today; they only pass `generator=` (#88).
- `wrap_text` moved from `pygamine.app.notice` to `pygamine.util.text_wrap` (exported as `pygamine.wrap_text`); it keeps a word wider than the width whole unless `break_words=True` (#82).
- `GameAudio` streams its music through `pygame.mixer.music` instead of decoding the whole track into a `mixer.Sound` (#37): `play_music()` no longer stalls the main thread (about 0.2 s for a 3-minute track) and the decoded copy (about 32 MB of PCM per track) is gone. The API, `loops` and the master x music volume (live, and re-applied on each `play_music()`) are unchanged. Differences: the music is not on channel 0 any more (`MUSIC_CHANNEL` stays exported and reserved but is unused), so `mixer.stop()`, `mixer.pause()` and `mixer.fadeout()` no longer affect it, `SoundManager.*(MUSIC_CHANNEL)` no longer reaches it, `stop_music()` also unloads the file, and a `play_music()` that can't load the file raises with the music already playing (and its paused state) left as it was. Chokepoint's `tests/test_master_volume.py` reads the music volume from `mixer.Channel(0)` and must read `mixer.music.get_volume()` instead. Tests that fake the mixer need a `mixer.music` with `load`, `play`, `pause`, `unpause`, `stop`, `unload` and `set_volume`.

## [1.0.0] — 2026-11-11

The first stable release. From here on, breaking changes bump the major version.
Chokepoint and Highrise pass their full suites and mypy against this release.

### Changed

- **Changed** the README badges: CI, release (latest tag, as there are no GitHub releases), license, coverage and Python, each linked (vectorviolet/chokepoint#150).
- **Changed** the Tiled loader module moved from `pygamine.assets.tilemap` to `pygamine.assets.tiledmap` (#41). `from pygamine import TiledMap` is unchanged; the old module path is removed, with no compatibility shim.
- **Changed** (breaking) the panel loaders reject empty or null YAML entries with a `ValueError` naming the panel/object and key, instead of an `AttributeError` or `KeyError` on `None`: an empty panel, group, object, object template or state entry, a `states:` that isn't a mapping, and a non-string `asset` or `hover`, both top-level and per state (#22).

### Fixed

- **Fixed** (breaking) the panel loader's `parent:` now also links the GameObject parent, so `active` (update, draw, events) follows the YAML hierarchy and a child of an inactive parent is inactive (#28). Games that deactivate a parent now hide its children. A parent in YAML must be a GameObject, as must a child that has a `parent:`; otherwise the loader raises a `TypeError`.
- **Fixed** `GameObject.set_parent` now fires `on_disable`/`on_enable` when linking changes whether the object is effectively active (for example, under an inactive parent) (#28).
- **Fixed** the panel loader unlinks an object from its parent when a same-named object replaces it (#28).

## [0.30.0] — 2026-11-04

### Added

- **Added** `pygamine.ui_widgets.tooltip.Tooltip` and `TooltipManager`: a tooltip with
  the object's localized name and its input-map key, shown after a 0.4 s hover, hidden on
  leave or click, kept on screen, one at a time. The game maps key names to icon images;
  keys without one show as `[F5]`. Declared in panels YAML with
  `tooltip: {text_key: ..., action: ...}`; `PanelLoader` takes an optional `tooltips`
  manager. Updates on rebinds and language changes. ADR
  `docs/decisions/0004-tooltips.md` (#35).
- **Added** `pygamine.util.input_map.InputMap`: named keyboard actions with a
  rebindable primary key, fixed alternates and fixed actions, `is_action`,
  `rebind` (reports the conflicting action), `swap`, `reset_defaults`,
  `to_dict()` / `from_dict()` with key names, and `on_changed` callbacks.
  Opt-in; nothing changes for games that don't use it. `pygamine.util.callbacks.run_callbacks` is the shared
  "run all, then ExceptionGroup" helper (localization uses it too). ADR
  `docs/decisions/0003-input-map.md` (#34).

### Changed

- **Changed** `PanelManager.current_panel` is now a property. Its setter calls
  `on_hidden()` on the old panel's objects that define it (tooltips use this to drop
  a pending hover). Code that sets `_panels` directly or builds a `PanelManager`
  without `__init__` must set `_current_panel` instead. Chokepoint and Highrise pass
  their full suites and mypy against this release unchanged (#35).

## [0.29.0] — 2026-11-04

### Added

- **Added** `pygamine.util.localization`: YAML string tables per language,
  `tr(key, **params)` with English fallback, `set_language()` that re-renders live
  `TextObject`s and fires callbacks, `text_key:` in panels YAML, and key-coverage
  and glyph-coverage checks for game CI. ADR `docs/decisions/0001-localization.md` (#23).
- **Added** `pygamine.assets.asset_resolver.AssetResolver`, a protocol for the
  `image_path` / `sound_path` / `font_path` lookups. The panel loaders, panel
  factories and `load_font` are annotated with it instead of `AssetManager`
  (type-only; `AssetManager` satisfies it) (#4).
- **Added** `Application.window_mode` (read-only property) and
  `Application.set_window_mode(mode)` (raises `ValueError` for an unknown mode),
  plus a module-level `pygamine.app.application.fit_rect(src_size, dst_size)` and
  `WINDOW_MARGIN`. `cycle_window_mode` and `restore_window_settings` share one
  mode-to-method mapping (#4).
- **Added** `HoverableStateObject.clear_hover()`: drops the mouse-hover state and
  redraws. `MenuController` uses it instead of writing the buttons' private
  `_hovered` / `_renderer`, and now types `buttons` and `audio` with the small
  `Focusable` and `SfxPlayer` protocols (`HoverableStateObject` and `GameAudio`
  satisfy them) (#4).

### Changed (breaking)

- **Changed** (breaking, for test code) `Application._window_mode` is now a
  read-only property that forwards to `Display`; code that assigned it must call
  `set_window_mode()` instead. Test fakes that build a `Game`/`Application`
  without running `__init__` (e.g. via `object.__new__`) must also set
  `app.display`, since every display call now goes through it. Real games are
  unaffected; Chokepoint and Highrise fix their fakes in their 0.29.0 bump PRs (#4).

### Changed

- **Changed** internal refactor of splash, assets, devtools, net and camera: the
  aspect-fit math of `ImageMedia` and `ImageSequenceMedia` is one `_fit_size`;
  `ImageSequenceMedia` hands its loader thread, queue and stop handling to a
  private `_FrameLoader`; `load_image` is split into `_cached_surface` and
  `_resolve_size` (it no longer mutates a `size` list the caller passed in);
  `Camera.update_with_mouse` uses `_edge_scroll_delta`; `run_briefly`,
  `mp4_converter.export_files` and `BaseServer.start` are split into smaller
  private helpers. No behavior change, public names and signatures unchanged (#4).
- **Changed** internal refactor of `Application`: `_present` is split into
  `_present_letterboxed` and `_present_scaled`, the three window-mode setters share
  `_apply_display`, and the private `_fit_rect` method became the module-level
  `fit_rect`. No behavior change (#4).
- **Changed** display handling moved into the new `pygamine.app.display.Display`
  (window modes, resolution, render scale, fixed-aspect fit, present, mouse
  scaling), owned by `Application` as `app.display`. `Application` API unchanged:
  every public method and attribute (including `display_surface`, `window`,
  `render_scale`, `window_mode`, `_window_mode` and the `on_canvas_resized` hook)
  still works and forwards to `Display`; subclass overrides of `WINDOW_MODES`, the
  three `set_*` mode setters, `set_window_mode`, `set_resolution` and `on_canvas_resized` are still
  honored, including from nested calls (F11, `cycle_resolution`, `reset_window_settings`). Private
  helpers that only the display stack used (`_rebuild_window_surface`,
  `_sync_mouse_scale`, `_windowed_physical_size`, `_query_screen_size`, ...) now
  live on `Display`. `COMMON_RESOLUTIONS`, `WINDOW_MARGIN`, `fit_rect` and
  `WindowMode` are still importable from `pygamine.app.application` (#4).
- **Changed** internal refactor of the panel loaders: `PanelLoader.load()` now
  calls a no-op `_preprocess(data)` hook that `PanelLoaderExt` overrides instead
  of copying `load()`; `_expand_in`, `_scale_def`, `_add_object` and
  `make_factory`'s builder are split into smaller helpers. No behavior change,
  public names and signatures unchanged (#4).
- **Changed** this repo's lock now resolves Pillow 13.0.0 (was 11.3.0) through
  a uv `override-dependencies` entry (`pillow>=13,<14`), which clears the open
  Pillow security alerts. Pillow comes in through moviepy (the `video` extra
  and the dev group), whose 2.2.1 release caps it below 12, and the converter
  also imports it directly, so `pillow` is now declared in both (without a
  lower bound, so the extra stays installable with pip). The override covers
  only this lock: `uv run --with moviepy pygamine-mp4-converter` and pip
  installs of `pygamine[video]` still follow moviepy's cap (#17).
- **Changed** ruff now enforces complexity ceilings: `C901` max-complexity 8, `PLR0912`
  max-branches 8, `PLR0915` max-statements 25 (`PLR0913` stays off). This closes
  the #4 audit (#4).

## [0.28.0] — 2026-11-03

### Added

- **Added** `GameObject.require_component(cls)` and
  `Component.require_component(cls)`: like `get_component()`, but the result
  is typed as the requested class (not Optional), and a missing component
  raises `LookupError` naming the object and the component type (also
  `LookupError` for a component not attached to an object).
  `get_component()` is unchanged (#14).
- **Added** `GameObject.require_image()` and `SpriteRenderer2D.require_image()`:
  the image typed as `pygame.Surface` (not Optional), raising `LookupError`
  naming the object if no image is set yet. `image` itself stays Optional,
  since it's legitimately unset before `set_image()` (#14).
- **Added** `clamp01(value)` in `pygamine.util.math_utils` (also exported
  from `pygamine`): clamps a value to 0-1. `GameAudio`, `SoundManager`,
  `Slider` and the splash fades use it instead of four copies of the same
  clamp (#4).

### Changed (breaking)

- **Changed** (breaking) `Application.window` is typed `pygame.Surface`
  instead of `pygame.Surface | None`: `__init__` always creates it (an empty
  placeholder that `set_fullscreen()` replaces with the real canvas), so
  games no longer need a `None` check before drawing on it. The internal
  `assert self.window is not None` checks are gone (#14).

### Changed

- **Changed** `GameAudio.set_master_volume()`, `set_music_volume()`
  and `set_sfx_volume()` are staticmethods now (were instance methods). They
  still write the one class-wide value on `GameAudio`, even when called
  through a subclass. Calls on an instance work as before; calls on the
  class work too (#4).
- **Changed** ruff's `PLR6301` (no-self-use) is enabled for `pygamine/`.
  `TypedJSONCodec._to_dict` is a staticmethod, `MenuController`'s private
  `_focus`/`_unfocus` helpers are inlined, and the `JSONCodec`/`PickleCodec`
  `encode`/`decode` methods stay instance methods (they implement `Codec`)
  (#4).

## [0.27.0] — 2026-10-28

- **Added** a master volume in `GameAudio`, class-wide like the SFX volume:
  `set_master_volume(v)` and `master_volume()` (0-1, default 1.0, clamped).
  The music plays at master × music and every SFX (pool channels and
  channel 1) at master × SFX, applied live, including sounds already playing.
  `effective_music_volume()` and `effective_sfx_volume()` return those
  products; a game that plays on a reserved channel of its own (e.g.
  Chokepoint's life-lost bell on channel 2) should set it to
  `effective_sfx_volume()` so the master volume applies there too.
- **Changed** `music_volume()` returns the music volume set (class-wide, like
  `sfx_volume()`), not the mixer's quantised read-back of channel 0, so it
  isn't multiplied by the master volume. It's a classmethod now (was a
  staticmethod); calls on the class or an instance work as before. A volume
  set on channel 0 directly (`SoundManager.set_volume(0, ...)`) is no longer
  reflected by it, and `play_music()` now sets channel 0 to the effective
  music volume before playing. `set_music_volume()` before `mixer.init()`
  stores the value instead of raising.
- **Changed** every function and method in `pygamine/` declares its return
  type (`-> None` included), and ruff's ANN201-ANN206 rules keep it that way
  in CI (`tests/` is exempt; its fixtures and helpers that return a value are
  annotated anyway). Annotation-only: no behaviour change. Side effects for
  type-checked callers: `load_image()` returns `Surface`, or
  `(Surface, size)` with `return_size=True`; the `make_*_factory()` functions
  return typed factories; `TiledMap.iter_objects()`,
  `SpatialGrid.query_radius()` / `query_rect()`, `GameObjectDict.values()`
  and `PanelManager.keys()` return typed iterators/views.
- **Changed** (breaking) the window-mode methods follow one verb style,
  `set_<mode>()`, with "fullscreen" as one word (as in SDL, Unity and
  Godot): `Application.minimize()` is renamed `set_windowed()` (it never
  minimized/iconified the window; it switches to windowed mode),
  `full_screen()` is renamed `set_fullscreen()`, and
  `borderless_full_screen()` is renamed `set_borderless_fullscreen()`.
  `cycle_window_mode()` (F11) is unchanged. Saved settings are unaffected:
  the `window_mode` values (`"fullscreen"`, `"borderless"`, `"windowed"`)
  and the `window_size` key are stored and read as before.
- **Changed** (breaking) `Application.minimized_size`, `minimized_width` and
  `minimized_height` are renamed `windowed_size`, `windowed_width` and
  `windowed_height`. They hold the constructor's `size` (the preferred
  windowed size, and the design resolution under `fixed_aspect=True`), not
  a minimized size.
- **Changed** (breaking) `Application.full_screen_size`, `full_screen_width`
  and `full_screen_height` are renamed `fullscreen_size`, `fullscreen_width`
  and `fullscreen_height`.
- **Changed** (breaking) `PanelLoader.pm` is renamed
  `PanelLoader.panel_manager`, matching the constructor argument it stores.
- **Changed** (breaking) `angle_between_delta()` is renamed
  `angle_of_delta()`, both in `pygamine` and `pygamine.util.math_utils`: it
  returns the angle of one delta vector, not an angle between two things.
- **Fixed** skipping the splash with Space, Enter or a click no longer also
  fires the game's menu (#7). The splash's skip press used to end with a
  KEYUP / MOUSEBUTTONUP the game still received, and menus that act on the
  release (e.g. Chokepoint's main menu) activated their button. `SplashScreen`
  now remembers each skip key or button pressed during the splash whose
  release it hasn't seen, and `Application` drops that release (and the key
  repeats before it) through the new `SplashScreen.swallow_held_input()`,
  whether it comes before or after the splash returns or the key is held
  across its end. A fresh press afterwards reaches the game as usual. A game
  with an event loop of its own should call `swallow_held_input()` too.
- **Fixed** the `ObjectFactory` type alias `PanelLoader.register()` takes
  now matches what factories actually receive, `(cfg, parent: Transform)`,
  not `(cfg, window_size)`.

## [0.26.0] — 2026-10-26

- **Changed** `GameAudio.play_sfx()` plays each sound effect on a free mixer
  channel from a pool (16 by default) instead of the one shared channel 1, so
  a new SFX no longer cuts off the one before it. It now returns the
  `Channel` it plays on, or `None` if the sound was dropped. Still callable
  on the class or an instance. Each sound file is decoded once and cached.
- **Changed** channels 0-2 (`RESERVED_CHANNELS = 3`) are reserved and never
  used for SFX: 0 is the music; 1 (the old `SFX_CHANNEL`) and 2 stay free for
  a game's own `SoundManager` use, e.g. a dedicated alert channel.
- **Changed** the SFX volume is kept by `GameAudio` (class-wide, since the
  mixer is global) and applied to every pool channel, including SFX already
  playing; channel 1 is kept at the same volume. `sfx_volume()` returns the
  value set, not the mixer's quantised read-back. Music volume is unaffected.
- **Added** `GameAudio.configure_sfx(channels=, steal_oldest=,
  max_copies_per_sound=)`, also accepted by the constructor as
  `sfx_channels=`, `steal_oldest=` and `max_copies_per_sound=` (left as None,
  each keeps its setting). When every pool channel is busy, the new sound is
  dropped (`steal_oldest=False`, the default), or, with `steal_oldest=True`,
  the SFX that has played longest is stopped for it. `max_copies_per_sound`
  (off by default) caps how many copies of one file play at once.

## [0.25.0] — 2026-10-26

- **Removed** (breaking) `Application.fetch_screen_dimensions()` and
  `Application.info_object`. `__init__` now sets `minimized_size` and
  `full_screen_size` (and their `_width`/`_height` parts) itself; the desktop
  size comes from the new private `_query_screen_size()`. The attributes are unchanged. No game called
  the removed method.
- **Removed** (breaking) `Application.mouse_pos`. It was always `(0, 0)`:
  nothing updated or read it. Use `app.mouse.position` for the cursor.
- **Changed** (breaking) `Application.width` and `Application.height` are now
  read-only properties derived from `size`, so the three can't drift apart. Assigning
  them directly no longer works; use `set_size()`.
- **Fixed** `Application.keys` and `Application.display_surface` are created in
  `__init__`. `keys` used to appear only on the first frame, so reading it
  earlier (e.g. during the splash) raised `AttributeError`.

## [0.24.0] — 2026-10-25

- **Added** the solid VectorViolet lockup and wordmark
  (`lockup-{dark,light}-solid.png`, `wordmark-{dark,light}-solid.png`) to
  `branding/vectorviolet/`, beside the glitch ones: no glitch lines, for
  small sizes and busy backgrounds.
- **Added** `licenses/`: the license texts of pygame-ce, pygamine and every
  native library pygame-ce bundles on Windows, macOS and Linux (SDL2 and its
  satellites, FreeType, libpng, libjpeg, libtiff, libwebp, Ogg/Vorbis, Opus,
  FLAC, mpg123, ...), with a README mapping each library to its text. Those
  licenses want their notices to travel with binary copies, so a game's build
  should ship this folder next to its executable.
- **Changed** `branding/NOTICE.md` separates the two cases: the `vectorviolet/`
  files may not be used without permission, while the third-party logos are
  subject to their owners' rules.

## [0.23.0] — 2026-10-25

- **Added** fade-in / fade-out options for splash media.
  `ImageSequenceMedia(..., fade_in_ms=0, fade_out_ms=0)` fades the clip in
  from black and out to black; the audio stays at full volume.
  `ImageMedia(..., fade_out_ms=0)` fades the image out after its hold.
  `standard_splash_media(audio, fade_in_ms=None, fade_out_ms=None)` applies
  the given fades to both items; left as None, each keeps its own default.
  Defaults are unchanged, so existing splashes look the same.
- **Changed** (breaking) `ImageMedia`'s `fade_ms` is renamed `fade_in_ms`,
  to pair with `fade_out_ms`.
- **Changed** a negative fade duration raises `ValueError`.
- **Changed** (breaking) the VectorViolet logos' `-light` / `-dark` suffixes
  are swapped to name the background they are for, as the brand guide
  defines them: `-dark` is now the white-artwork version for dark
  backgrounds, `-light` the black-artwork one for light backgrounds. Swap
  the suffix in any `source: branding` entry that uses them.

## [0.22.0] — 2026-10-25

- **Changed** the publisher splash is renamed to `branding/vectorviolet/splash/`
  (frames + `meta.yaml`) and `branding/vectorviolet/splash.ogg`;
  `standard_splash_media()` loads the new names.
- **Added** VectorViolet lockup and wordmark PNGs (`lockup-{dark,light}-glitch.png`,
  `wordmark-{dark,light}-glitch.png`) to `branding/vectorviolet/`, so every game
  can show the publisher logo through `source: branding` instead of keeping its
  own copy.
- **Changed** `branding/itch.io/` is renamed to `branding/itchio/`; update
  `source: branding` manifest entries that use `folder: itch.io/...`.
- **Added** `branding/NOTICE.md`: the branding files are not covered by
  pygamine's MIT license.

## [0.21.0] — 2026-10-25

- **Changed** `branding/` is organised by owner: `vectorviolet/` (the
  publisher splash clip and audio), `pygame/` (the pygame-ce logo),
  `github/` and `itch.io/` (their official logo files).
  `standard_splash_media()` reads the new locations. Frozen builds still
  bundle the whole folder as `pygamine/branding`.
- **Added** `source: branding` for asset-manifest entries: the `folder`
  is then relative to pygamine's `branding/` instead of the game's
  `assets/<category>/`, so a game can show the bundled platform logos,
  e.g. `{source: branding, folder: github, name: GitHub_Invertocat_White}`.
  `BRANDING_DIR` now lives in `pygamine.assets.asset_path` (still
  importable from `pygamine.app.splash_screen`).

## [0.20.1] — 2026-10-25

- **Changed** the shared splash's second slide (`branding/pygame_logo.png`)
  from the original pygame logo to pygame-ce's "powered" logo, rendered
  from the SVG at https://pyga.me/docs/logos.html ("These logos are
  available for use in your own game projects"). It sits on a transparent 1920x1080 canvas so
  the fit-to-screen scaling shows it at about 60% of the screen width.

## [0.20.0] — 2026-10-25

- **Added** `Camera.center_on(world_pos)`: scrolls so a world point sits
  at the viewport centre, clamped at the map edges like any scroll.
- **Added** a `frames` argument to `Camera.update_with_mouse()` (default
  1.0, the old behaviour): how many frames' worth of edge scroll the call
  covers, so a host can keep the scroll rate independent of its frame
  rate by passing elapsed_ms / frame_ms.
- **Fixed** full-window objects (`size: WINDOW`, e.g. a popup's dim
  overlay) being shifted off the window's top-left when the window's
  aspect ratio differs from the authored layout's (16:10 vs 16:9 left a
  60px uncovered strip): their position is now scaled, not centre-remapped.

## [0.19.0] — 2026-10-24

- **Added** `pygamine.devtools.smoke.run_briefly(app, frames=30)` for host
  projects' smoke tests: runs the app's real `run()` -- splash, any `run()`
  override, main loop -- for a few frames, then stops it. Building a
  `Game()` and rendering panels never exercised that path, which is how
  0.15.0's second-splash-run crash reached highrise's releases unseen. The
  splash plays through to its natural end (the clock is fast-forwarded
  while it's up) rather than being skipped, since skipping a
  `skip_completely` splash never reaches that crash; a hang raises instead
  of stalling CI.

## [0.18.0] — 2026-10-24

- **Added** `standard_splash_media(audio_manager=None)`: the splash every
  game opens with -- the publisher clip (with its audio), then the pygame
  logo -- so it's identical across projects and changes in one place.
  Its assets ship in `pygamine/branding/` (240 frames + `meta.yaml`, the
  clip's `.ogg`, the logo), resolved next to the package, not a game's
  `assets/`. A frozen build must bundle that folder as data:
  `(str(ROOT / "src/pygamine/pygamine/branding"), "pygamine/branding")`.
  Without an audio manager it plays the clip through its own `GameAudio`.
- **Added** `GameAudio.stop_music()` and `SoundManager.stop(channel)`.
- **Fixed** `SplashScreen.run()` crashing with `IndexError` when called on
  a splash that already finished (regression from 0.15.0's rewrite; the
  old version returned at once). A game that shows the splash itself and
  then reaches `Application.run()`, which shows it again -- highrise does
  -- crashed on startup.
- **Changed** `ImageSequenceMedia` stops its audio when it ends or is
  skipped, instead of pausing it: a paused channel stays busy forever,
  since nothing ever resumes a splash clip's audio. Start a game's own
  music after the splash, as before.
- The repository moved from `umutcanekinci/pygamine` to
  **`https://github.com/vectorviolet/pygamine`**, alongside the games that
  use it. GitHub redirects the old URL, but consumers should point their
  `.gitmodules` at the new one (then `git submodule sync`) rather than rely
  on the redirect, which breaks if a new repo ever takes the old name.

## [0.17.1] — 2026-10-24

- **Fixed** `load_font` silently ignoring `bold` / `italic` for fonts
  registered in the asset manifest -- only the SysFont fallback honoured
  them, so switching a panel from a system font to a bundled file quietly
  dropped its bold. Font files now get pygame's synthetic bold/italic;
  for a real weight, register its own file (e.g. `*-Bold.ttf`) and leave
  the flag off. No current consumer combines a manifest font with these
  flags, so nothing renders differently today.

## [0.17.0] — 2026-10-24

- **Added** the `pygamine-mp4-converter` devtool
  (`pygamine.devtools.mp4_converter`): turns a video into numbered `.jpg`
  frames plus a `meta.yaml` (fps, frame_count, size) in `frames/`, and its
  audio into an `.ogg` -- exactly what `ImageSequenceMedia` plays. Rerunning
  clears stale frames. Needs moviepy (which bundles ffmpeg), the new
  optional `video` extra; from a host project:
  `uv run --with moviepy pygamine-mp4-converter intro.mp4 -o out`.
  Previously a loose script outside any repo.
- **Changed** `PanelLoader` scales a numeric `speed` (px/s) by the UI
  scale, like positions and sizes, so a `ScrollingPanel` keeps pace with
  its scaled layout instead of crossing smaller windows faster.

## [0.16.0] — 2026-10-24

- **Added** a `sequences:` section to the asset manifest, for image
  sequences (folders of numbered frames): `{folder, name, extension}`
  resolves to the folder `assets/images/<folder>/<name>/` holding
  `*.<extension>` frames (default `jpg`). Backed by the new
  `SequencePath` (with `frame_paths()`) and
  `AssetManager.sequence_path(key)`; `validate()` reports a sequence
  whose folder has no frames, not just a missing path.
- **Changed** `ImageSequenceMedia` reads its frame rate from a
  `meta.yaml` (`fps: ...`) in the frames folder when `fps` isn't passed,
  falling back to `DEFAULT_SEQUENCE_FPS` (30) as before. A mismatched
  rate makes the picture drift from the audio and end early or late.
  It also accepts a `SequencePath`, taking its frames (of its
  `extension`) from it.

## [0.15.0] — 2026-10-24

- **Breaking:** `SplashScreen` now plays a list of `SplashMedia` items
  instead of loading image paths itself:
  `SplashScreen(image_paths, fade_ms, hold_ms)` becomes
  `SplashScreen([ImageMedia(path, fade_ms=..., hold_ms=...), ...])`.
  `ImageMedia` keeps the old per-image fade-in/hold behaviour.
- **Breaking:** Escape no longer ends the whole splash; like a click,
  Space or Enter it skips only the current item. Pass
  `skip_completely=True` to make any skip end the whole splash (which also
  stops the current item, so its audio doesn't keep playing).
- **Added** `ImageSequenceMedia`: plays a folder of numbered `.jpg` frames
  as a video, with optional audio through `GameAudio`. Frames stream from a
  background thread into a small bounded buffer; the frame shown is derived
  from elapsed time, so it stays in sync with the audio and drops late
  frames rather than drifting. No video-decoding dependency -- convert a
  video to frames + `.ogg` ahead of time.
- **Added** `ScrollingPanel` (`type: scrolling_panel` via the new
  `make_scrolling_panel_factory`): a clipped viewport (its `position` /
  `size`) that adopts the panel objects named in `targets` and scrolls them
  upward at `speed` px/s, looping or stopping (`loop: false`, then
  `is_finished`). Adopted objects are removed from the panel, so the
  scroller alone updates, draws and forwards events to them.
- **Added** `PanelLoader` calls `on_panel_loaded(panel)` on each object of a
  panel once the whole panel has loaded, for objects that need siblings
  declared after them. **Added** `GameObjectDict.pop()`.
- **Changed** `AssetManager.load_manifest()` and the `*_path()` lookups
  share one helper per concern; unknown-key errors for fonts and sounds
  now list known keys too, like images already did.
- `SplashMedia`, `ImageMedia`, `ImageSequenceMedia`, `ScrollingPanel` and
  `make_scrolling_panel_factory` are exported from the package root.

## [0.14.1] — 2026-07-30

- **Fixed** `test_resource_root_falls_back_to_project_root_when_not_frozen`,
  broken the moment [0.14.0]'s new CI matrix actually ran this repo's own
  test suite as its own standalone checkout for the first time (previously
  this test only ever ran nested inside a host project's `src/pygamine/`,
  since that's the only context anyone had run it in) -- it asserted
  against `Path(__file__)`, silently assuming the ambient checkout
  happened to be vendored inside a host project three levels down, which
  isn't true when pygamine's own repo is checked out on its own (exactly
  what CI does, and what a plain `git clone` + `pytest` does too). Fixed
  by building a fake `<root>/src/pygamine/pygamine/assets/paths.py` tree
  in `tmp_path` and pointing `paths.py`'s own `__file__` at it, so the
  test no longer depends on where the suite itself happens to be checked
  out. Confirmed it still catches the real regression it was written for
  (reverting to the pre-[0.13.1] `parents[3]` fails it again).

## [0.14.0] — 2026-07-29

- **Added** a real Python version compatibility matrix (3.12/3.13/3.14) to
  the `test` CI job -- `classifiers` has claimed all three since day one,
  but CI only ever ran the one version pinned for lint/typecheck/coverage,
  so that claim was never actually verified. Split into two jobs: `test`
  (the new 3-version matrix, no coverage) and `coverage` (single pinned
  3.12 run, still the one that generates/commits the badge -- coverage
  numbers come from one canonical version, not the compatibility matrix).
  Manually verified full suite (650 tests), ruff, and mypy all clean on
  3.13 and 3.14 before adding the matrix, not just "it installs".

## [0.13.1] — 2026-07-29

- **Fixed** a real regression from [0.13.0], caught immediately by a
  consumer's own test suite (chokepoint's config loader): `paths.py`'s
  move into `assets/` made it one directory deeper
  (`pygamine/paths.py` -> `pygamine/assets/paths.py`), so
  `resource_root()`'s `Path(__file__).resolve().parents[N]` needed `N`
  to grow from `3` to `4` -- it didn't, so every host project's
  `resource_root()` silently resolved one level too shallow (landing on
  `<project>/src/pygamine` instead of `<project>/`) the instant it
  stopped being frozen-only and someone actually loaded a real
  cwd-relative config path. `test_resource_root_falls_back_to_project_
  root_when_not_frozen` didn't catch this at review time because it only
  asserted `root.is_dir()` -- true at *any* ancestor depth of a real
  file, not just the correct one -- strengthened to verify
  `resource_root()` actually contains this repo's own known file at its
  fixed relative path instead.
- **Fixed** a matching gap in the [0.10.0]/[0.13.0] import migrations:
  they only scanned each consumer's `src/`/`bench/`/`__main__.py`, never
  each project's own `tests/`/`scripts/` directories -- 6 files across 4
  projects (`chokepoint`, `highrise`, `standoff`, `artifical-chaos`)
  still had deep-path `from pygamine.<old path> import X` imports
  referencing pre-reorg module locations, broken by [0.13.0]. Migrated
  to the top-level API along with everything else.

## [0.13.0] — 2026-07-29

- **Changed** (breaking for deep-path imports only): reorganized the 21
  loose files that previously sat directly in the package root into
  subpackages, mirroring the README's own existing module-map sections
  so no new mental model was invented, just made literal:
  - `app/` — `application`, `mouse`, `camera`, `splash_screen`, `debug`
  - `assets/` — `asset_path`, `asset_manager`, `image`, `font`,
    `sprite_sheet`, `database`, `save_store`, `tilemap`, `paths`
  - `panels/` — `panel_manager`, `panel_loader`, `panel_loader_ext`,
    `panel_factory`
  - `util/` — `utils`, `math_utils`, `spatial_grid`

  `ecs/`, `ui_widgets/`, `net/`, `devtools/` were already organized and
  are unchanged. The package root now holds only `__init__.py` and
  `py.typed`.

  This is invisible to every consumer already on the curated top-level
  API (`from pygamine import X`) -- verified by round-tripping all 70
  exported names through `pygamine._EXPORTS` after the move -- since
  only `_EXPORTS`' *values* (which submodule defines each name) changed,
  not its keys. Only deep-path imports (`from pygamine.<old path> import
  X`) break; there were none left in any of the 6 consumer projects after
  the [0.10.0] top-level-API migration, but any code still using the old
  paths needs updating (see the module map for the new locations, or the
  git history of `pygamine/__init__.py` for the exact old→new mapping).

## [0.12.0] — 2026-07-29

- **Changed** (breaking): standardized the debug-info reporting API across
  `Camera`/`Mouse`/`StateObject` -- all three now expose a plain `.info()`
  method returning `tuple[str, dict]`. Previously all three disagreed:
  `Camera.info()` (method, no prefix), `Mouse.get_info()` (method, `get_`
  prefix), `StateObject.get_info` (a **property** with a `get_` prefix --
  the actively misleading combination, since a property already reads
  like an attribute; naming it `get_X` invites calling it as
  `get_info()`, which would `TypeError` on the returned tuple). Found by
  a real consumer call site (chokepoint's debug overlay) mixing all
  three conventions in one list literal. `Mouse.get_info()` ->
  `Mouse.info()`; `StateObject.get_info` (property) -> `StateObject.info()`
  (method).

## [0.11.0] — 2026-07-29

- **Fixed** a real bug in `MouseInteractive.is_mouse_over()`: its
  parent-offset branch (`self.parent.rect + self.rect`) would raise
  `TypeError` if ever triggered -- `pygame.Rect` doesn't support `Rect +
  Rect` -- and, confirmed by grepping every consumer project, nothing
  anywhere ever actually sets a bare `self.parent` on a
  `MouseInteractive` object (parenting goes through `Transform`'s own
  `.parent` field everywhere, e.g. `self.rect.set_parent(...)`, which
  already bakes the parent's offset into absolute coordinates at
  `set_position()` time). The branch was dead *and* broken; removed it --
  `is_mouse_over` now just calls `self.rect.collidepoint(...)` directly.
- **Removed** `PanelLoader._resolve_position`/`_resolve_size`: confirmed
  dead via 0% coverage and zero call sites anywhere -- panel factories
  (`make_factory`, etc.) already resolve position/size themselves.
- **Added** `pytest-cov` to the dev group and wired up coverage
  reporting + a `.github/badges/coverage.json` badge in this repo's own
  CI and README, dogfooding the `pygamine-coverage-badge` console
  script every host project's CI now runs. Coverage sat at 97% before
  this release surfaced the two items above (both now covered,
  currently 98%) -- it was previously untracked, unlike every project
  that depends on this package.
- **Added** direct unit tests for `MouseInteractive` (`is_mouse_over`/
  `is_clicked`), previously only exercised indirectly through
  `StateObject`/`Slider`/`InputBox`'s own tests, which never hit every
  branch (a non-left mouse button, visibility toggling mid-press, an
  unrelated event type in between press and release).

## [0.10.0] — 2026-07-29

- **Added** `DatabaseError` to the curated top-level API (`from pygamine
  import DatabaseError`) -- an omission from when `database.py` was
  rewritten to raise it instead of `sys.exit()`ing.

## [0.9.0] — 2026-07-29

- **Added** `pygamine.paths`: `resource_root()`/`resource_path()`, the
  frozen-vs-source filesystem anchor every host project's `__main__`
  chdirs into at startup. Extracted after finding the exact same
  `resource_root()` function body duplicated (only the module docstring
  varied) across `chokepoint`/`highrise`/`hunted`/`standoff`'s own
  `src/util/paths.py`. Those four now re-export from here instead of
  carrying their own copy of the implementation.
- **Added** a `pygamine-coverage-badge` console script
  (`pygamine.devtools.coverage_badge`), replacing the byte-identical
  `scripts/make_coverage_badge.py` five sibling projects each carried a
  copy of. Host CI now runs `uv run pygamine-coverage-badge` instead.
- **Fixed** the README's `[tool.uv.sources]` note, which claimed (as of
  the 0.3.0-era text) that no host project lists `pygamine` under
  `[project.dependencies]`, making the override "inert boilerplate
  everywhere." All six now do list it, and `uv.lock` confirms the
  override is genuinely active (`source = { editable = "src/pygamine" }`)
  — corrected the note instead of leaving it telling people a working
  mechanism is dead weight.

## [0.8.0] — 2026-07-29

- **Changed** (breaking): `InputBox` now matches every other widget's
  conventions (`StateObject`, `Slider`, `TextObject`) instead of predating
  them -- it's `GameObject`-based and takes `parent`/`pos`/`size`/`anchor`
  instead of raw `x, y, w, h`, and accepts a `font` instead of always
  building `pygame.font.Font(None, 32)` on every keystroke. Focus state is
  now `.focused` (was `.active`, which collided in meaning with
  `GameObject.active`). Border color is exposed as `.border_color`; text
  color is a fixed `text_color` instead of switching with focus state the
  way the border does. Migration: `InputBox(x, y, w, h)` -> `InputBox(pos=(x,
  y), size=(w, h))`.
- **Changed** `GameAudio` no longer duplicates `SoundManager`'s
  play/clamp-volume logic -- it's now a 2-channel (music/sfx) convenience
  layer built on top of `SoundManager`'s generic per-channel primitives,
  adding only the music pause/resume/toggle state SoundManager has no
  opinion on. No public API change for either class. `SoundManager` gained
  `pause(channel)`/`unpause(channel)` (previously only reachable through
  `GameAudio`'s music-specific methods).
- **Removed** `image.load_image`'s dead `1/3`-means-"one-fifth-of-source"
  sentinel -- grepped every consumer project; nothing used it. It was a
  fragile float-equality check on top of an already-undocumented legacy
  convention.

## [0.7.0] — 2026-07-29

- **Changed** (breaking): `Database.connect()`/`.execute()` no longer
  `print()` and `sys.exit()` the whole process on failure -- they raise the
  new `pygamine.database.DatabaseError` instead, so a consumer can catch,
  log, or recover instead of the process dying mid-frame. `connect()` also
  no longer returns a `bool`; call it and handle `DatabaseError` (or let it
  propagate) instead of checking a return value. `execute_safely()` now
  disconnects in a `finally`, so a failed query no longer leaks an open
  connection the way a mid-call `sys.exit()` used to skirt around by
  killing the process before it mattered. Paths are now built with
  `pathlib.Path` instead of string concatenation, matching `SaveStore`'s
  convention; `Database.__init__` also gained an optional `directory`
  parameter (defaults to `"databases"`, the prior hardcoded value) for the
  same reason `SaveStore` has one.
- **Added** a `LICENSE` file (MIT) -- the package is public and
  pip-installable from GitHub but never actually declared a license.
- **Added** a `py.typed` marker (PEP 561) plus `[tool.setuptools.package-data]`
  so type checkers pick up this package's inline hints when it's installed,
  not just when it's vendored on `sys.path` inside the same checkout being
  checked.
- **Added** a `typecheck` CI job (`mypy`), deliberately permissive to match
  `[tool.ruff.lint]`'s "start narrow" precedent: no `--strict`, untyped
  function bodies aren't checked yet. Fixed the handful of real issues it
  surfaced: `Application`'s `self.window: Surface | None` dereferenced
  without narrowing in `_fit_rect`/`_sync_mouse_scale`/`_present`/
  `draw_mouse` (added `assert self.window is not None` guards -- true for
  the whole lifetime of these calls, since `__init__` always populates it
  before any of them can run), `Mouse.position` inferred as `tuple[int,
  int]` from its `(0, 0)` initializer despite being assigned floats in
  `update()`, and a stale `# type: ignore[override]` on
  `Transform.update()` that mypy's default (non-strict) mode never
  actually needed.
- **Fixed** two stray Turkish-language fragments left in comments/docstrings
  (`asset_path.py`, `utils.py`) -- translated to English.
- **Changed** `.idea/` project files are no longer tracked in the repo
  (IDE-local config, not shared-library source) -- added to `.gitignore`
  and untracked.

## [0.6.0] — 2026-07-29

- **Changed** (breaking): renamed the package/distribution/repository from
  `pygame_core`/`pygame-core` to **`pygamine`** -- PyPI already has an
  unrelated package literally named `pygame-core` (and a near-identical
  `pygame-pygame-core`), so publishing this under that name was never
  actually available. `import pygamine` replaces `import pygame_core`
  everywhere (deep-path imports too: `pygamine.ecs.game_object`, etc.);
  the GitHub repository itself moved to
  `https://github.com/umutcanekinci/pygamine` (old URL redirects, but
  consumers should point `.gitmodules`/`pyproject.toml` at the new one
  directly rather than relying on that indefinitely). No behavioral
  changes -- this is a pure rename, every module/class/function keeps its
  previous name and semantics.

## [0.5.0] — 2026-07-28

- **Added** `Application.restore_window_settings(saved_settings)`,
  `.window_settings()`, and `.reset_window_settings()` -- the window-mode/
  resolution slice of a `SaveStore`-style settings dict, extracted after
  chokepoint and standoff both independently grew the exact same three
  private methods (`_restore_window_mode`/`_save_settings`/
  `_reset_settings`) around this. Deliberately has no opinion on
  audio/gameplay settings a project also wants to persist alongside it --
  merge `window_settings()`'s dict into a larger one before saving.

## [0.4.1] — 2026-07-28

- **Fixed** a real regression from 0.4.0, caught immediately by a consumer's
  own test suite: `GameObject.image` was a read-only property, which broke
  every entity that manages its own image directly with no `SpriteRenderer2D`
  involved at all (e.g. one rendered straight from text) and expects a plain
  `self.image = ...` assignment to keep working -- `AttributeError: property
  'image' of 'GameObject' object has no setter`. `image` is now a full
  property backed by `_image`: a direct assignment takes priority over the
  `SpriteRenderer2D` fallback, exactly matching the pre-0.4.0 behavior for
  anything that never explicitly sets it.

## [0.4.0] — 2026-07-28

- **Changed** (breaking): `Camera.draw(surface, entity)` now reads `entity.image`
  directly instead of guessing between `entity.rotated_image` (when
  `entity.is_rotated`) and `entity.get_component(SpriteRenderer2D).image` --
  `Camera` no longer imports or knows about `SpriteRenderer2D`, ECS
  components, or rotation at all. `GameObject` gained a default `image`
  property (resolves to the attached `SpriteRenderer2D`'s image, or `None`
  without one) satisfying the new `Drawable` protocol for free; an entity
  that switches between multiple images (a rotated variant of its base
  sprite, an animation frame, ...) overrides that property itself instead
  of `Camera` special-casing `is_rotated`/`rotated_image` by name.
  Consumers with their own rotating/multi-image entities (e.g. chokepoint's
  `RotatableObject`) need to add an `image` property override before
  bumping past this version, or rotated sprites will silently render
  un-rotated instead of raising.

## [0.3.1] — 2026-07-28

- **Added** a CI lint job (`ruff check .`) and a `[tool.ruff.lint]` config,
  deliberately narrow: `F` (pyflakes — real bugs) and `I002` specifically
  (enforces `from __future__ import annotations` repo-wide via isort's
  required-imports check, not the full `I` sort-order category). Fixed the
  handful of files this caught: two real files missing the future import
  (`animation_clip.py`, `ui_widgets/input_box.py`), an unused `pathlib.Path`
  import, and every test file that was also missing it.
- **Fixed** a real bug this surfaced: `MouseInteractive.is_clicked()` computed
  a local `pressed` variable that was never used, and had a string literal
  positioned one line too late to actually function as the method's
  docstring (docstrings must be the first statement in the body).
- **Added** type hints (return types, mostly) to `Component`/`Behaviour`/
  `MonoBehaviour`, `Database`, `Camera`, `MouseInteractive`/`Anchorable`
  (`utils.py`), and a full pass (hints + a class docstring) on
  `ui_widgets/input_box.py`, which previously had neither.

## [0.3.0] — 2026-07-28

- **Added** a curated public API at the package root: `from pygamine import
  Application, GameObject, Camera, ...` now covers the ~66 names actually used
  across every consumer project, resolved lazily (PEP 562 module `__getattr__`)
  so importing a lightweight name never forces optional dependencies
  (`pyyaml`/`pytmx`) that a consumer might not otherwise need. Deep-path
  imports still work unchanged.
- **Added** `Application.splash` / `Application.show_splash()` — `run()` calls
  it automatically before the main loop, replacing the identical `run()`
  override + comment every consumer project had duplicated for this.
- **Added** `Application(..., fixed_aspect=True)` — locks `self.window` to the
  constructor's `size` as a genuine fixed design resolution regardless of the
  real display's shape, letterboxing/pillarboxing it with black bars
  (`Mouse.offset` added to keep click coordinates correct) instead of either
  distorting it or letting the default dynamic-canvas behavior reveal extra
  world space on a mismatched monitor.
- **Changed** `AnimationClip` now lives in its own `ecs.components.animation_clip`
  module instead of inside `animator.py` (which still re-exports it — source
  compatible either way).
- **Changed** every ECS/rendering module from tab to space indentation (no
  functional change, pure PEP 8 cleanup).
- **Fixed** README's module map, which was missing 7 modules including the
  entire `net` (protocol/transport) subsystem.
- **Fixed** (documentation) — every consumer's `[tool.uv.sources]` override for
  an editable local install had no effect, since none of them actually listed
  `pygamine` under `[project.dependencies]`; documented in the README so
  it's not copy-pasted as dead boilerplate again.

## [0.2.0] — 2026-07-08

- **Changed** (breaking): `self.window` is now dynamically rebuilt to always
  match the real display's current size/aspect ratio (scaled by the new
  `render_scale`), instead of being a fixed authored-resolution surface
  scaled onto the display via `pygame.FULLSCREEN | pygame.SCALED`. Consumers
  relying on the old fixed-canvas behavior need `fixed_aspect=True` (added in
  0.3.0) to get an equivalent result.
- **Added** `render_scale` — decouples internal render resolution from the
  real display's, so a project can render at a fraction of the display's
  pixels and let `_present()` upscale.
- **Changed** (breaking) the `windowed_resolution` API was renamed to
  `resolution`, and window mode / resolution became independent settings —
  picking a resolution no longer forces a mode switch.
- **Added** a windowed-resolution picker (`available_resolutions()`,
  `cycle_resolution()`, `set_resolution()`, `clear_resolution_override()`) and
  a borderless-fullscreen window mode (screen-filling, no exclusive mode
  switch — avoids the flash/flicker of a real display-mode change).
- **Added** `SaveStore` — JSON-backed key-value persistence for settings/saves,
  atomic writes, plus `SaveStore.delete()`.
- **Added** a `Slider` UI widget, registered as a panel factory type.
- **Fixed** the window re-centering on every `minimize()`, not just at startup.
- **Fixed** `_scale_def`'s centre-remapping for non-top-left anchors landing
  off-screen.

## [0.1.2] — 2026-07-07

- **Added** a real test suite (one file per module) and CI.
- **Fixed** F11 fullscreen toggle: tracked window-mode state explicitly
  instead of comparing `.size`, which could desync from the actual mode.
- **Fixed** `size: WINDOW` in `make_gui_object` using `parent.size` instead of
  `parent` directly.
- **Fixed** a missing `pytmx` dependency declaration.

## [0.1.1] — first tracked version

Baseline: packaging consolidated into `pyproject.toml` (`setup.py`/
`requirements.txt` dropped). Everything before this point (the initial
`Application`/`Mouse`/`PanelManager`/`AssetManager`/ECS core, ~60 commits) predates
this changelog and was never versioned — see `git log` for that history directly.
