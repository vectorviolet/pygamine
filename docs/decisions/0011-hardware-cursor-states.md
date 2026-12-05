# 0011. Hardware mouse cursor with named states

Status: accepted (owner, 2026-11-30, via Chokepoint #172). Issue: #87.

## Context

Games drew their custom cursor as a sprite every frame (`Mouse.set_cursor_image`, The Hunted's
own `Cursor`). That cursor lags a frame behind the real mouse and freezes when the game stalls.
The operating system's cursor does neither. But a hardware cursor is in screen pixels, while the
game draws at its design resolution and is scaled to the window.

## Decision

- **API on `Mouse`**: `set_cursors({name: (image_or_path, hotspot)}, *, integer_scale,
  native_size, software, initial)`, `set_cursor_state(name_or_None)` and the read-only
  `cursor_state`. Image and hotspot are in design pixels. `None` restores the system cursor.
  Invalid input raises `ValueError` before anything changes.
- **Scaling**: the factor is the inverse of `Mouse.scale` (the smaller of x and y when they
  differ, so a cursor is never stretched). The image is scaled with `pygame.transform.scale`
  (nearest-neighbor) and the hotspot is rounded the same way. Default is fractional (the cursor
  tracks the window exactly, with up to half a screen pixel of hotspot error); `integer_scale`
  rounds the factor to a whole number (at least 1) for uniform pixel art; `native_size` never
  scales.
- **When it rebuilds**: `Mouse.scale` became a property whose setter refreshes the cursor, so
  every path that `Display` already uses to keep the mouse in sync (resize, fullscreen, F11
  window modes, render scale) also rebuilds it, with no new hook. `pygame.mouse.set_cursor` is
  called only when the state or the factor changed; `Cursor` objects are cached per state for
  the current factor.
- **Web**: pygame-ce's `Cursor` with a surface uses SDL's color cursor support. SDL2's
  Emscripten backend implements `SDL_CreateColorCursor` (it turns the surface into a CSS
  `cursor: url(...)` on the canvas). The first version of this ADR defaulted to the software
  path there because it was untested. It was verified in Chrome under pygbag (2026-11-30, #92),
  so `software=None` now means hardware everywhere; the `pygame.error` fallback to the software
  path stays. The software path (`Mouse.draw()` blits the state image at the mouse position
  minus the hotspot, at design size, and hides the system cursor) remains for
  `software=True`. Two things differ on the web:
  - **Displayed size**: the page scales the canvas with CSS (a 1920 px canvas is drawn 960 px
    wide in the itch.io embed), and a CSS cursor image is in CSS pixels, not canvas pixels. So
    the factor is also multiplied by `web.canvas_display_ratio()` (the canvas's
    `getBoundingClientRect().width` over its `width`). That gives the same cursor size relative
    to the game as on desktop, embedded or fullscreen. The ratio is the smaller of the width and
    height ratios (never stretched; covers uneven CSS scaling and letterboxing). It is applied
    before `integer_scale` rounds (so the cursor stays a whole-number scale), and `native_size`
    on the web means one image pixel per canvas pixel (the ratio alone). Nothing is read while
    no hardware states are defined or `software=True`. A fullscreen toggle or page resize fires
    no pygame event, so `Mouse.update()` re-reads the ratio every 0.5 s (two cheap JS calls a
    second) and the `scale` setter reads it too; the cursor is rebuilt only when the resulting
    factor changed. Desktop never reads it.
  - **128 px cap**: Chrome ignores a CSS cursor image larger than 128 px per side and shows
    the default arrow. On the web the built cursor is clamped to `MAX_WEB_CURSOR_SIZE` (128) on
    its longer side, the hotspot scaled with it. Desktop is not capped.
- **Visibility**: `set_cursor_visible` stays an instance method and remembers the request. The
  OS cursor's visibility is decided in one place (`_apply_visibility`) from (requested visible,
  path, active state): hidden while the software path draws a state, otherwise as requested.
  `False` hides the OS cursor and the software state; `True` shows the game's cursor again.
  Switching path with a new `set_cursors()` first puts the system arrow back (so a stale game
  image never stays on the OS cursor), then re-derives visibility.
- **Failure and timing**: the hardware cursor is applied once `pygame.display` is initialized
  (`update()` retries until then). If creating or setting it raises `pygame.error` (SDL refusing
  color cursors, e.g. during a mode switch), that Mouse logs a warning and uses the software
  path from then on, so the cursor is never left half-applied. Nothing is needed on quit: the OS restores the system
  cursor when the process ends.
- **`set_cursor_image` stays** as the software path for cursors that animate, rotate or are
  composited into the frame.

## Rejected

- Scaling in `Application`: `Mouse` already owns the scale and the cursor, one place is enough.
- Per-frame polling for scale changes: a setter catches it exactly when it happens. (The web's
  displayed canvas size has no such hook, so it is polled twice a second.)
- Listening for `resize` and `fullscreenchange` in a page script for the displayed size: more
  state and latency-free only on paper (the CSS layout settles a frame later), for a check that
  costs two JS calls per half second.
