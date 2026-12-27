# pygamine

[![CI](https://github.com/vectorviolet/pygamine/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/vectorviolet/pygamine/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/tag/vectorviolet/pygamine)](https://github.com/vectorviolet/pygamine/tags)
[![License: MIT](https://img.shields.io/github/license/vectorviolet/pygamine)](LICENSE)
[![Coverage](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/vectorviolet/pygamine/badges/coverage.json)](https://github.com/vectorviolet/pygamine/actions/workflows/tests.yml)
[![Python 3.12+ | pygame-ce](https://img.shields.io/badge/python-3.12%2B%20%7C%20pygame--ce-3776AB?logo=python&logoColor=white)](https://github.com/pygame-community/pygame-ce)

Shared pygame-ce utilities used across personal game projects. Provides an `Application` base, a component-based game-object layer, a YAML-driven panel/UI system, asset loaders, and a handful of helpers (camera, sprite sheet, audio, database).

See [CHANGELOG.md](CHANGELOG.md) for what changed between versions — useful before bumping a consumer project's submodule pointer. Since 1.0.0, breaking changes only land in a MAJOR version.

## Installation

This package is consumed as a **git submodule** by the host project — typically vendored under `src/pygamine/` and added to `PYTHONPATH` (or `sys.path`) by the host's entry point.

```bash
git submodule add https://github.com/vectorviolet/pygamine.git src/pygamine
```

Then in the host's entry script:

```python
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src" / "pygamine"))

# Now imports work:
from pygamine import Application
```

The package's public API is re-exported at the top level (`pygamine/__init__.py`), so `from pygamine import Application, GameObject, Camera, ...` covers the classes/functions most consumers need — deep-path imports (`from pygamine.ecs.game_object import GameObject`) still work too, for anything not surfaced there.

It can also be installed via pip directly from GitHub:

```bash
pip install git+https://github.com/vectorviolet/pygamine.git
```

Requires Python 3.12+ and `pygame-ce`.

### A note on `[tool.uv.sources]`

Every current host project's `pyproject.toml` also carries:

```toml
[tool.uv.sources]
pygamine = { path = "src/pygamine", editable = true }
```

This override only takes effect for a dependency `uv` actually resolves —
i.e. it requires `"pygamine"` to also be listed under
`[project.dependencies]`. Every current host project does list it there,
so `uv sync` installs this submodule in editable mode (`uv.lock` shows
`source = { editable = "src/pygamine" }`) rather than relying on
`sys.path` alone — the `sys.path` insertion above is still what makes
`import pygamine` work for anything invoked without going through `uv`
(e.g. a frozen PyInstaller build), so keep both. A host project that
skips `"pygamine"` in `[project.dependencies]` gets an inert
`[tool.uv.sources]` block — the override only ever matters alongside a
matching dependency entry.

## Module map

### Game loop
| Module | Exports | Notes |
|---|---|---|
| `app.application` | `Application` | Top-level run loop (`init/run/handle_event/update/draw`), fullscreen toggle, debug overlay hook, `self.splash`/`show_splash()`, opt-in `fixed_aspect` letterboxing |
| `app.logs` | `logs` (the module) | Session log files and the crash report; see [Logs and crash report](#logs-and-crash-report) |
| `app.mouse` | `Mouse` | Cursor position; named hardware cursor states (`set_cursors`/`set_cursor_state`, scaled with the window, software fallback) or a software custom-cursor `GameObject` |
| `app.camera` | `Camera` | Edge-scroll camera with world↔screen transforms |
| `app.pacing` | `FramePacer` | Frame cap behind `Application.set_fps_limit()`: sleeps, then spins the last 1.5 ms, so 144/165 are exact. `Application.fps`, `refresh_rate()` and `set_vsync()` (always False for now, ADR 0013) sit next to it |
| `app.splash_screen` | splash helper | Pre-loop splash render |
| `app.debug` | `Debug`, `FrameStats`, `DebugPanel` | Debug overlays. F1: `Application` draws a panel (FPS, frame time and work time without the wait for the cap, frame cap and screen refresh rate, window mode and size, canvas size, current panel, object under the mouse, game and pygamine versions, plus the lines of `debug_lines()`); a game's own `draw_debug()` still works. F2: borders around the current panel's objects, the one under the mouse highlighted; a game outlines its world sprites in `draw_debug_borders()` with `Debug.draw_rect()`/`draw_circle()`/`draw_label()` (ADR 0014). `Debug.get_font()` caches the font. Steam/NVIDIA overlay FPS counters show N/A for pygame-ce desktop games (frames go through SDL's window surface, not a graphics swap chain), so this panel is the in-game FPS readout |

### Assets
| Module | Exports |
|---|---|
| `assets.asset_path` | `AssetPath`, `ImagePath`, `FontPath`, `SoundPath`, `PathLike` |
| `assets.asset_manager` | `AssetManager` — loads images/sounds/fonts from a YAML manifest |
| `assets.image` | `load_image`, `scale`, `scale_by`, `nine_slice_scale` |
| `assets.font` | `load_font` (asset-key first, falls back to `SysFont`) |
| `assets.sprite_sheet` | `SpriteSheet` (`from_path`, `strip`, `grid`, `frame`) |
| `assets.database` | `Database`, `DatabaseError` — thin SQLite wrapper, stores `.db` under `databases/` |
| `assets.save_store` | `SaveStore` — JSON-backed key-value persistence for settings/saves under `saves/`, atomic writes |
| `assets.tiledmap` | `TiledMap` — Tiled `.tmx` loader (pytmx-backed): tile dims, object-group iteration, offscreen pre-render, camera-aware draw |
| `assets.paths` | `resource_root`, `resource_path` — cwd anchor that works from source and inside a frozen PyInstaller bundle; a host's entry point `chdir()`s into `resource_root()` at startup |

### Panel / UI system
| Module | Exports |
|---|---|
| `panels.panel_manager` | `PanelManager` — named panels with `current_panel` switching |
| `panels.panel_loader` | `PanelLoader` — YAML → objects via registered factories; `object_templates` inheritance and layout groups |
| `panels.panel_factory` | `make_factory`, `make_text_factory` |

### ECS
| Module | Exports |
|---|---|
| `ecs.game_object` | `GameObject` (active/hierarchy/`invoke[_repeating]`/components) |
| `ecs.game_object_dict` | `GameObjectDict` — named child container with lifecycle dispatch |
| `ecs.game_object_list` | `GameObjectList` — plain-list variant of the same dispatch (`handle_event`/`update`, skipping inactive objects) |
| `ecs.state_object` | `StateObject`, `HoverableStateObject` |
| `ecs.animated_sprite` | `AnimatedSprite`, `AnimatedSpriteFactory` |
| `ecs.game_audio` | `GameAudio` — music streamed through `pygame.mixer.music`, SFX on a pool of free channels (a full pool drops the new sound by default), with music, SFX and master volume control |
| `ecs.sound_manager` | `SoundManager` — static per-channel volume/play helpers on top of `pygame.mixer` |
| `ecs.components.component` | `Component`, `Behaviour` |
| `ecs.components.transform` | `Transform` — anchored pos/size relative to parent |
| `ecs.components.sprite_renderer2d` | `SpriteRenderer2D` |
| `ecs.components.rigidbody2d` | `Rigidbody2D` |
| `ecs.components.animator` | `Animator`, `AnimationClip` |

### UI widgets
| Module | Exports |
|---|---|
| `ui_widgets.text_object` | `TextObject` — single- or multi-state label |
| `ui_widgets.menu_controller` | `MenuController` — keyboard-navigable button list |
| `ui_widgets.input_box` | `InputBox` |
| `ui_widgets.mouse_interactive` | `MouseInteractive` — hover and click tracking mixin |
| `ui_widgets.anchorable` | `Anchorable`, `resolve_size`, `ANCHORS` — position a widget against its parent's anchor |
| `ui_widgets.odometer` | `Odometer` — rolling-digit number display (only the changed digits roll; color, draw offset, plate clipping) |
| `ui_widgets.tooltip` | `Tooltip`, `TooltipManager` — hover tooltip with key prompt |

### Utilities
| Module | Exports |
|---|---|
| `util.math_utils` | Vector and angle helpers |
| `util.text_wrap` | `wrap_text` — word wrap for a pygame font (optional `max_lines` with an ellipsis, optional `break_words`) |
| `util.spatial_grid` | `SpatialGrid` — uniform spatial hash grid; turns O(N²) neighbour/overlap queries into roughly O(N) |

### Dev tools
| Module | Exports |
|---|---|
| `devtools.web_build` | `WebBuildConfig`, `LogoImage`, `TitleText`, `LoaderLook`, `stage`, `build`, `main` — the shared pygbag web build and loader template (ADR 0008) |
| `devtools.store`, `devtools.store_drift`, `devtools.store_testing` | `StoreConfig`, `main` — the shared itch.io store tools (`gen`, `check`, `drift`) and the shared tests for a game's store tests (ADR 0009) |
| `devtools.devlog_index`, `devtools.devlog_index_testing` | `DevlogIndexConfig`, `main` — the shared devlog and ADR index generator (`gen`, `check`) and the shared tests for a game's devlog tests; also ships the shared codespell word list (ADR 0010) |
| `devtools.smoke` | `run_briefly` — drives an `Application` through its real startup path |
| `devtools.coverage_badge`, `devtools.mp4_converter` | the `pygamine-coverage-badge` and `pygamine-mp4-converter` commands |

### Networking

GUI-free and application-agnostic — these classes move framed messages over TCP and report back via callbacks; they never hold a reference upward into application logic. Used by `standoff` (see its own docs for a worked example); most single-player projects don't need this section at all.

| Module | Exports |
|---|---|
| `net.protocol` | `Protocol` — wire framing (4-byte length prefix + body) and pluggable `Codec`s: `JSONCodec` (default, safe for untrusted peers), `TypedJSONCodec`, `ProtocolError`; there is no pickle codec because unpickling peer bytes runs arbitrary code |
| `net.transport` | `Connection`, `BaseClient`, `BaseServer` — socket plumbing built on `Protocol`, callback-driven |

## Quick examples

### Load a sprite sheet → animated sprite

```python
from pygamine import SpriteSheet, AnimatedSprite

frames = SpriteSheet.from_path("coin_strip4.png").strip(4)
coin = AnimatedSprite(frames=frames, fps=8, pos=(100, 100))
# inside the game loop:
coin.update()
coin.draw(surface)
```

### Asset path helpers

```python
from pygamine import ImagePath, FontPath, SoundPath

ImagePath("player")  # → assets/images/player.png
ImagePath("hero", "sprites")  # → assets/images/sprites/hero.png
FontPath("comic")  # → assets/fonts/comic.ttf
SoundPath("jump")  # → assets/sounds/jump.ogg
```

All `AssetPath` subclasses implement `__fspath__`, so they can be passed directly to `pygame.image.load` / `pygame.font.Font` / `pygame.mixer.Sound`.

### Localization

```python
from pygamine.util.localization import localization, tr, set_language

localization.load("config/lang")  # en.yaml (required), tr.yaml, ...
localization.on_language_changed(
    lambda code: volume_label.set_text(tr("settings.volume", percent=80))
)  # text the game formats itself
set_language("tr")  # re-renders every text_key label at once
```

`config/lang/en.yaml`: `_meta: {name: English}` plus nested keys
(`settings: {title: Settings}`). In panels YAML use `text_key: settings.title`
instead of `text:` (optional `text_params:` fills `{placeholders}`). Missing keys fall back to English; a key missing in English
raises `KeyError`. In your tests call `localization.check_key_coverage()` and
`localization.check_glyph_coverage("assets/fonts/Game.ttf")` (both return `{}` when
clean). Before reloading a panel call `panel_manager.remove_panel(name)` so its
labels stop following language changes. See
`docs/decisions/0001-localization.md`.

### Input map

```python
from pygamine.util.input_map import InputMap

keys = InputMap()
keys.declare("tower1", pygame.K_1, alternates=[pygame.K_KP1])
keys.declare_fixed("menu", pygame.K_ESCAPE)
if keys.is_action(event, "tower1"):
    ...  # KEYDOWN of 1 or keypad 1
clash = keys.rebind("tower1", pygame.K_q)  # None, or the action to swap with
settings["keys"] = keys.to_dict()  # {"tower1": "q"}; keys.from_dict(...) loads
```

See `docs/decisions/0003-input-map.md`.

### Tooltips

```python
from pygamine.ui_widgets.tooltip import TooltipManager

tips = TooltipManager(keys, font, icons={"f5": "assets/keys/f5.png"})  # icons optional
loader = PanelLoader(panel_manager, window, assets, tooltips=tips)
```

```yaml
pause_button:
  type: button
  tooltip: {text_key: hud.pause, action: pause}   # action optional
```

Shows after 0.4 s (`delay_ms`), hides on leave and click, stays on screen, one at a time.
`icons` maps `pygame.key.name` strings to image paths (or is a function doing so); keys
without an icon show as `[F5]`. Rebinds and language changes update it. Switching
panels hides it (`PanelManager.current_panel`); pass `mouse=` your `Mouse` if the game scales its window. See `docs/decisions/0004-tooltips.md`.

### Database

```python
from pygamine import Database

db = Database("savefile")
rows = db.execute_safely(
    "SELECT name, value FROM scores ORDER BY value DESC LIMIT 10",
    fetch=True,
)
```

`execute_safely` handles connect/commit/disconnect in one call; use `connect/execute/commit/disconnect` directly when you need to batch operations. Any failure raises `DatabaseError` (`from pygamine import DatabaseError`) — catch it (or let it propagate) rather than checking a return value.

### Logs and crash report

Installed builds have no console. One call at startup, before anything that can fail, keeps a
log of each session and reports crashes (ADR 0015):

```python
from pygamine.app import logs

logs.setup("mygame", "1.2.0")
logs.run_guarded(main)  # the game's own entry function
```

- The root `logging` logger writes INFO and up to one file per session, so a game just uses
  `logging.getLogger(__name__)`. The files are named after the start time in UTC. The newest 10
  are kept: in
  `packaged_data_dir("mygame", "logs")` in a packaged build (on Windows
  `%APPDATA%\VectorViolet\mygame\logs`), in `logs/` in the current folder from source (add it
  to `.gitignore`). On the web it all goes to the browser console.
- An uncaught exception writes its traceback to the file. On the main thread it also opens a
  system message box with "Open logs folder" and "Close"; a crash on another thread is only
  logged. `faulthandler` writes native crashes there too.
- Run the entry point through `logs.run_guarded(main)`: without it a windowed PyInstaller build
  shows its own "Unhandled exception in script" dialog after the message box.
- After a session that did not end normally, `Application` shows a notice on the next start.
  Translate it under the `notice.last_session_crashed` key, and the one without the
  "Settings > Logs" part (Android) under `notice.last_session_crashed_no_button`.
- A game that quits without `Application.exit()` or leaving the main loop calls
  `logs.end_session()` first.
- For a "Logs" button in Settings: show it when `logs.can_open_logs_folder()` (False on the web
  and Android) and call `logs.open_logs_folder()`.

The logs stay on the player's computer; nothing is uploaded. They can contain player names and
server addresses.

## Code style

- **Formatting:** Black-compatible, enforced by `ruff format` (line length 88, double quotes,
  otherwise Black's defaults; see `[tool.ruff.format]` in `pyproject.toml`).
- **Lint:** `ruff check`, deliberately narrow (see `[tool.ruff.lint]`).
- **CI:** runs both, plus `mypy`.

Run both locally before committing:

```bash
uv run --group dev ruff format .          # reformat
uv run --group dev ruff check .           # lint
uv run --group dev ruff format --check .  # what CI runs: fails if anything would be reformatted
```

The commit that first applied the formatter is listed in `.git-blame-ignore-revs`. To have
`git blame` skip it and show the real author of each line:

```bash
git config blame.ignoreRevsFile .git-blame-ignore-revs
```

## Adding a new module

1. Create `pygamine/<subpackage>/<module>.py` — pick the subpackage from the
   module map above (`app`, `assets`, `panels`, `ecs`, `ui_widgets`, `net`,
   `util`); add a new subpackage only if the module genuinely doesn't fit
   any existing one.
2. Add the public names to `pygamine/__init__.py`'s `_EXPORTS` dict (and the
   matching `TYPE_CHECKING` import, kept in sync with it) so `from pygamine
   import <Name>` works — this is the form consumers should use; deep-path
   imports (`from pygamine.assets.image import load_image`) still work too,
   for anything not surfaced there.
3. No reinstall required when consumed as a submodule on `sys.path`.