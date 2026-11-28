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
  Helpers: `is_web`, `open_in_new_tab`, `is_fullscreen`, `watch_fullscreen`, `set_fullscreen`, `toggle_fullscreen`, `take_fullscreen_change`,
  `take_fullscreen_failure`, and the focus helpers `watch_focus`, `take_focus_loss`,
  `is_page_focused`. Game-specific helpers (highrise's `storage_available`, `show_notice`) stay
  in the games. It is a plain submodule (`from pygamine import web`), not a lazy top-level
  export.
- **Fullscreen is a request:** a browser answers `requestFullscreen()` later, or refuses. So
  `set_fullscreen(on)` only asks; `is_fullscreen()` is the browser's real state. The calls go
  through a page script, installed once at startup (`watch_fullscreen()`, which `Application`
  calls in `__init__` on the web, so even the first F11 is covered). It starts each request with
  clean flags, catches the Promise rejection for `take_fullscreen_failure()`, latches
  `fullscreenchange` for `take_fullscreen_change()` (also in frames the game doesn't run, such
  as a hidden tab), and calls `preventDefault` on the `F11` keydown so the browser's native
  fullscreen can't toggle behind the game's back. A browser that ignores `preventDefault` on F11
  would still work, but native and game state could drift apart until the next request.
- **`window_mode` on the web:** the browser has two modes. `set_fullscreen()`,
  `set_windowed()`, `set_window_mode("fullscreen"|"windowed")` and `cycle_window_mode()` (F11)
  all go through one request path that keeps the requested state in `_web_fullscreen_request`, so
  `window_mode`, `_window_mode` and `_is_fullscreen` report the requested mode at once. One
  request at a time: another call while one is pending is ignored (no double request). The
  poll (`_poll_web_fullscreen()`, once per frame) settles it on the first of: a
  `fullscreenchange`, a refusal, the requested state reached, or 2 s (`WEB_REQUEST_TIMEOUT_MS`);
  after that `window_mode` is the browser's real state, so a request can never stick (a hidden
  tab can leave fullscreen again before the game runs a frame). Unsupported on the web:
  `"borderless"` (`set_window_mode`, `set_borderless_fullscreen`) raises `ValueError`, and
  `restore_window_settings()` / `reset_window_settings()` do nothing (the browser only goes
  fullscreen from a key press, so a saved mode can't be applied at startup); the first
  `set_fullscreen` in `__init__` goes straight to the Display, not through a request.
  `window_settings()` reports the page's mode. The Display's own mode means nothing there. A game
  that overrides `cycle_window_mode` without calling `super()` gets none of this on the web.
- **Default on:** `Application` wires F11 itself; the games all did the same override, so
  they can delete it after the bump.
- **The F11 label:** `ModeLabel` (`pygamine/app/mode_label.py`) names the new mode after F11:
  a dark rounded pill, bottom center, held 1.5 s, faded out over 0.3 s, real time, drawn last
  (so it also shows while paused). The F11 handler shows it, not `cycle_window_mode()` (a
  settings row calling that already shows the mode). On desktop it shows right away, but only
  if `window_mode` really changed (an override that skips `super()` may change nothing); on the
  web the handler marks its own request and the label shows when that request settles with the
  browser really in the requested state, never for a refusal, a request from a settings row, or
  a request that was ignored because another was pending. Text is the localization key
  `window_mode.<mode>` (`ModeLabel.TEXT_KEYS` lists them so a game's "unused key" test can
  whitelist them) with an English fallback, so a game needs no language-file change. Off with
  `mode_label.enabled = False`; restyled by assigning a new frozen `ModeLabelStyle`. The pill is
  rendered once per `show()`; a frame only sets its alpha and blits.

## Rejected

- Keeping the helpers per game: three copies drifted already.
- Reading the browser state only: right after F11 it still shows the old mode, so a label
  or settings row would flicker or lie.
- Reusing the games' existing keys (`display_settings.modes.*`, `window_mode_*`): they differ
  per game and are uppercase.
