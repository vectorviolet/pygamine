# 0007. Version label and how a packaged build knows its version

Status: accepted (owner, 2026-11-29: menus only, `v1.1.0` for releases and `v1.1.0-dev` from source, engine default off, games opt in). Issue: #68.

## Context

Every game wants a small version label in the corner of its menus. A source run can read
`pyproject.toml`, but a PyInstaller bundle and a pygbag build have no project root, so
the version has to travel with the build.

## Decision

- **Source of the version:** the game's `pyproject.toml` (`[project] version`), the file the
  game already bumps at a release. `pygamine.assets.version.game_version()` reads it with
  `tomllib` and returns `v<version>` (packaged build or web) or `v<version>-dev` (source).
- **Bundling the file (not a generated file):** the game's build puts its own
  `pyproject.toml` in the bundle: PyInstaller `datas=[("pyproject.toml", ".")]` (it lands in
  `sys._MEIPASS`, where `resource_path()` looks); the pygbag stage (`scripts/build_web.py`)
  copies it next to `main.py` (the working directory in the browser, as for saves). One
  source of truth, nothing generated that can go stale, and nothing to commit. Any file with a
  `[project] version` works, so a stage may write a minimal one. A build that forgets it makes
  `game_version()` raise a `RuntimeError` naming the missing file, so a smoke test that draws
  a menu with the label on catches it.
- **Packaged test:** `paths.is_packaged()` (public now; it was `_is_packaged`) or
  `web.is_web()`. The web is always a release build: nobody runs from source in a browser.
- **The label:** `VersionLabel` (`pygamine/app/version_label.py`), `Application.version_label`.
  Off by default (`enabled = False`). It draws only where the game calls
  `version_label.draw(app.window)`, so menus show it and gameplay never does; the engine doesn't
  guess what a menu is. Small low-contrast text (16 px, light gray, opacity 110, 8 px margin),
  bottom-right. `ui_scale` multiplies size and margin (finite and positive), but the font shrinks as far as needed so the label always stays under the notice pill's row. The font renders at its final pixel size
  on the canvas, so it is crisp at any canvas size. `VersionLabelStyle` restyles it (a
  `font_file` for the game's font, `antialias=False` for pixel-crisp text).
- **Clear of the notice:** the notice pill is bottom-center and its bottom is 40 px above the
  screen's bottom; the label lives in the margin below that line, whatever the `ui_scale` (the font shrinks to fit). A game draws the label in its
  own `draw()`, before `Application` draws the notice slot (last), so a notice always wins.

## Rejected

- A generated `_version.py`: a build step that can go stale or be forgotten, and one more
  file per game.
- `importlib.metadata`: games aren't installed distributions, so a bundle has no metadata.
- The engine drawing the label itself in menus: it can't tell a menu from gameplay without
  a new notion of "menu state" in every game.
- A flag the game sets to hide `-dev` on the web: one rule (the web is a release) is simpler
  and matches how the web build is made.
