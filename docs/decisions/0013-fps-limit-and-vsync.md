# 0013. Runtime frame cap, refresh rate and VSync

Status: accepted (owner, 2026-12-06: plain cap, no VSync for now). Issue: #25 (consumer: chokepoint#118).

## Context

Games want a "Frame rate" setting: a cap that changes while the game runs, the screen's
refresh rate, VSync where it works, and a measured FPS for an on-screen counter. All numbers
below were measured on one Windows 11 PC (pygame-ce 2.5.8, SDL 2.32.10, Python 3.13, one
165 Hz monitor, 1920x1080), with real windows.

## Decision

- **Cap:** `Application.set_fps_limit(n | None)` and `fps_limit`. The cap lives in `_fps` (0 =
  none) as before, so existing readers keep working. 0, negatives, floats and bools raise;
  the constructor's `fps` is still the starting cap (0 still means none there).
- **Measured FPS:** `Application.fps` is `frame_stats.fps`, the one source the F1 overlay
  uses; `frame_stats` ticks every frame, debug mode or not.
- **Refresh rate:** `Application.refresh_rate()` calls `pygame.display.get_current_refresh_rate()`
  on every use (about 6-20 us) and maps "no window" and 0 to None. It returned 165 in
  windowed, borderless and fullscreen. Nothing is cached, so mode changes and monitor moves
  are followed; a second monitor could not be tested here.
- **Pacing:** `FramePacer` (sleep most of the wait, spin the last 1.5 ms, fractional deadline
  without drift or catch-up bursts). `Clock.tick` is still called without a cap so
  `clock.get_time()` keeps working. The web keeps `clock.tick(cap)` untouched.
- **VSync: `set_vsync()` returns False for now.** See below.

### Pacing measurements

A 0.8 ms busy frame, 3 s per row. `tick` and `tick_busy_loop` take whole milliseconds, so 144
and 165 land on 6 ms (about 166 fps) or worse; `tick` also oversleeps.

| cap | method | fps | frame-time sd | p99 frame | CPU |
|---|---|---|---|---|---|
| 60 | tick | 60.3 | 0.549 ms | 17.80 ms | 5% |
| 60 | tick_busy_loop | 62.5 | 0.037 ms | 16.17 ms | 98% |
| 60 | hybrid (chosen) | 60.0 | 0.015 ms | 16.71 ms | 10% |
| 144 | tick | 152.6 | 0.547 ms | 8.03 ms | 12% |
| 144 | tick_busy_loop | 166.7 | 0.011 ms | 6.03 ms | 97% |
| 144 | hybrid (chosen) | 144.0 | 0.015 ms | 7.00 ms | 24% |
| 165 | tick | 152.0 | 0.543 ms | 8.14 ms | 12% |
| 165 | tick_busy_loop | 166.7 | 0.023 ms | 6.04 ms | 96% |
| 165 | hybrid (chosen) | 165.0 | 0.007 ms | 6.08 ms | 31% |

Of the CPU column, about 5-13% is the test's own 0.8 ms of work. The hybrid is the only one
with the right rate and a steady frame; it spends about 1.5 ms per frame spinning (a spin
margin of 0.5 ms was cheaper but jittered on a loaded machine; 1.0 ms had a 13 ms outlier once).

### VSync measurements

`pygame.display.set_mode(size, flags, vsync=1)` without SCALED or OPENGL, frames timed with
`display.update()` and no cap (about 600-1100 fps without VSync):

| situation | frame rate | VSync really on |
|---|---|---|
| first window of the process: windowed, borderless, fullscreen | 154-165 fps | yes |
| any later `set_mode()` in the same process (a mode change) | 240-790 fps | **no**, though `is_vsync()` says True |
| same, but `display.quit()` + `display.init()` before `set_mode()` | 161-165 fps | yes |
| `set_mode(vsync=0)` after a VSync window | unlocked, `is_vsync()` False | off, as asked |
| SCALED + vsync=1 | 349-1066 fps | no (`display.update()` does not block) |
| OPENGL | `display.update()` raises; needs `flip()`, which Display does not use | not tried further |

So the flag works only for the first window; `is_vsync()` cannot be trusted afterwards, and
the mode setters run `set_mode()` on every change. The only way found to get it back is to
destroy and recreate the video system on each mode change. That loses the window caption and
icon, the mouse visibility and the hardware cursor (`Mouse` would need a hook to re-apply
them), flashes the window, and breaks the "failed attempt leaves the old display working"
rule unless the old mode is rebuilt by hand. Mouse coordinates, render scale and letterboxing
are not the problem (the surface is the same kind), the window lifecycle is.

**Decided by the owner (2026-12-06): (c), the plain cap, for now.** `set_vsync()` returns False
in every mode and changes nothing, and a game uses a plain cap at `refresh_rate()` (the hybrid
pacer is steady at that cap but can tear; #104 tracks real VSync in case it does). The options were: (a) recreate the video system on mode changes while VSync is
wanted; (b) SCALED, which changes how the whole game is drawn and did not lock here either;
(c) keep the plain cap.

## Consequences

- Games that set `app._fps` directly (chokepoint's benchmark script) still work.
- `Application.clock.tick()` no longer sleeps; the pacer does. The splash still paces itself
  with `clock.tick(fps)` and the cap at the time it starts.
- A splash shown in the middle of the loop (not the startup one, which runs before the first
  `frame_stats.tick()`) puts its whole duration into `frame_stats` for one second; not
  changed here.
- **Not the same frame rate as before:** the cap is exact now. At 165 the old `Clock.tick`
  ran about 152 fps and the pacer runs 165 (about 8.5% faster); a game that steps its
  simulation per frame instead of by elapsed time runs that much faster at the same cap.
- `clock.get_rawtime()` now includes the wait for the cap (the old `tick()` slept inside it);
  `get_time()` and `get_fps()` are unchanged.
- The constructor checks `fps` like `set_fps_limit()` (0 = no cap still works; negatives and
  non-ints raise), so `fps_limit` never returns a value the setter rejects. The active games
  pass 60 or 165.
