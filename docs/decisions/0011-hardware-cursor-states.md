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
  `cursor: url(...)`), so it probably works under pygbag, but this was not tested in a real
  browser (moderate confidence; the owner verifies at adoption). Until then `software=None`
  means: hardware on desktop, software on the web. The software path blits the state image at
  the mouse position minus the hotspot in `Mouse.draw()`, at design size, and hides the system
  cursor. Passing `software=False` on the web is the switch to try the hardware cursor there.
- **Visibility**: `set_cursor_visible` became a classmethod (still callable on the class or an
  instance) that remembers the request. `False` hides the OS cursor and the software state;
  `True` shows the game's cursor again. Nothing is needed on quit: the OS restores the system
  cursor when the process ends.
- **`set_cursor_image` stays** as the software path for cursors that animate, rotate or are
  composited into the frame.

## Rejected

- Scaling in `Application`: `Mouse` already owns the scale and the cursor, one place is enough.
- Per-frame polling for scale changes: a setter catches it exactly when it happens.
