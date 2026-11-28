# 0006. Web helpers, browser fullscreen and the F11 label

Status: accepted (owner, 2026-11-20: hunted ships its local copy first, then moves over; 2026-11-28: the F11 label). Issue: #58.

## Context

Chokepoint, highrise and the-hunted each kept a near-identical `src/util/web.py` (the browser side
of the pygbag build) and a `cycle_window_mode` override so F11 works in the browser. The engine
already knows about the web (`ALPHA_BLIT`, `SaveStore`'s `localStorage`), so the copies belong
in it.

## Decision

- **One module:** `pygamine.web` is the only place that touches pygbag's `platform.window`.
  Everything else asks `is_web()` and calls its functions, so tests patch `sys.platform` and
  `platform.window` (a shared `browser` fixture with a fake page, in `tests/conftest.py`).
  Helpers: `is_web`, `open_in_new_tab`, `is_fullscreen`, `set_fullscreen`, `toggle_fullscreen`,
  `take_fullscreen_failure`, and the focus helpers `watch_focus`, `take_focus_loss`,
  `is_page_focused`. Game-specific helpers (highrise's `storage_available`, `show_notice`) stay
  in the games. It is a plain submodule (`from pygamine import web`), not a lazy top-level
  export.
- **Fullscreen is a request:** a browser answers `requestFullscreen()` later, or refuses. So
  `set_fullscreen(on)` only asks; `is_fullscreen()` is the browser's real state. The calls go
  through a page script (run with `eval`, once) that catches the Promise rejection, records it
  for `take_fullscreen_failure()`, and also calls `preventDefault` on the `F11` keydown so the
  browser's native fullscreen can't toggle behind the game's back and desync it. The script
  needs the browser to honor `preventDefault` on F11; browsers that don't would still work, but
  could show native and game state apart until the next request.
- **`window_mode` on the web:** the browser has two modes. `Application.cycle_window_mode()`
  (F11) asks the browser and keeps the requested state in `_web_fullscreen_request`, so
  `window_mode`, `_window_mode` and `_is_fullscreen` report the requested mode at once and the
  browser's real one after it settles (or the old one again if refused). While a request is
  pending another F11 is ignored: no double request. `_poll_web_fullscreen()` settles it once
  per frame. The Display's own mode means nothing on the web. A game that overrides
  `cycle_window_mode` without calling `super()` gets none of this.
- **Default on:** `Application` wires F11 itself; the games all did the same override, so
  they can delete it after the bump.
- **The F11 label:** `ModeLabel` (`pygamine/app/mode_label.py`) names the new mode after F11:
  a dark rounded pill, bottom center, held 1.5 s, faded out over 0.3 s, real time, drawn last
  (so it also shows while paused). The F11 handler shows it, not `cycle_window_mode()` (a
  settings row calling that already shows the mode). On desktop it shows right away; on the web
  only once the browser has really switched, never for a refused request. Text is the
  localization key `window_mode.<mode>` (`ModeLabel.TEXT_KEYS` lists them so a game's "unused
  key" test can whitelist them) with an English fallback, so a game needs no language-file
  change. Off with `mode_label.enabled = False`; restyled by assigning a new frozen
  `ModeLabelStyle`. The pill is rendered once per `show()`; a frame only sets its alpha and
  blits it.

## Rejected

- Keeping the helpers per game: three copies drifted already.
- Reading the browser state only: right after F11 it still shows the old mode, so a label
  or settings row would flicker or lie.
- Reusing the games' existing keys (`display_settings.modes.*`, `window_mode_*`): they differ
  per game and are uppercase.
