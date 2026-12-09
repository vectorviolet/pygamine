# 0006. Web helpers, browser fullscreen, the F11 label and the shared notice

Status: accepted (owner, 2026-11-20: hunted ships its local copy first, then moves over; 2026-11-28: the F11 label, the shared notice). Issues: #58, #63.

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
  `is_page_focused`, and `storage_available` (can the page keep localStorage; added for #82, also
  exported as `pygamine.storage_available`). Game-specific helpers (`show_notice`) stay
  in the games. It is a plain submodule (`from pygamine import web`).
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
- **The shared notice (#63):** the label's pill became one bottom-center slot (`BottomSlot` in
  `pygamine/app/notice.py`, `Application.notice_slot`) that the F11 label and notices share; the
  newest wins, so a new notice or F11 label replaces what is showing at once. Not top center:
  Chrome's own fullscreen notification sits there. `app.notice.show(key, fallback, *, hold_ms=6000)`
  takes the text from localization (English `fallback` when the game has no key), wraps it to at
  most two lines, holds it 6 s and fades it 0.5 s, on real time, drawn last, so it shows while
  paused; the pill is rendered once per show. `ModeLabel`, `ModeLabelStyle` (now a `PillStyle`
  plus its timing) and `mode_label` keep their names and behavior. Restyling the shared look:
  assign a `PillStyle` to `notice_slot.style`.
- **The private-window notice:** on the web the first frame shows `notice.private_window`
  ("Progress is saved in this browser. Private windows don't keep it."), once per page load
  (`web.private_window_notice_shown()`), always, because a private window can't be detected: highrise's
  measurements (Chrome 158 on Windows, normal profile vs `--incognito` vs an off-the-record
  context; [devlog](https://github.com/vectorviolet/highrise/blob/main/docs/devlog/2026-11-28-private-window-hint.md),
  PR 111) show the same `estimate().quota` (10 GiB), the same heap limit, and working OPFS,
  `webkitRequestFileSystem`, IndexedDB and `storage.persisted()` (false) in all three, so the old
  "tiny incognito quota" trick no longer works. Firefox and Safari were not measured.
  `Application(private_window_notice=False)` turns it off. Engine keys: `Notice.TEXT_KEYS`.
  Newest wins applies to it too: an F11 label (or a game notice) within its first 6 s replaces
  it. Accepted by the owner's rule, not a bug.

![A two-line notice](../img/notice-two-lines.png)

## Rejected

- Keeping the helpers per game: three copies drifted already.
- Reading the browser state only: right after F11 it still shows the old mode, so a label
  or settings row would flicker or lie.
- Reusing the games' existing keys (`display_settings.modes.*`, `window_mode_*`): they differ
  per game and are uppercase.
- Detecting a private window and warning only then: not possible (see the measurements above).
- A second pill for notices: two messages could overlap or stack; one slot where the newest wins
  keeps one message on screen.

## Update 2026-12-09

The private `_window_mode` and `_is_fullscreen` aliases named above were removed in 1.2
(issue #115). On the web `window_mode` reports the requested mode at once and the
browser's real state after it settles, so `window_mode == "fullscreen"` replaces
`_is_fullscreen`.
