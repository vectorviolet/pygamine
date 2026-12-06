# 0014. Debug borders (F2) and the F1 panel

Status: proposed. Issue: #103 (consumer: chokepoint#224).

## Context

F1 shows the frame statistics only. The owner wants object borders on their own key and more
numbers in the panel, in every game, without a cost while they are off.

## Decision

- **Keys:** F1 (panel) and F2 (borders) are independent flags on `Application`. F2 is free in
  all four active games. Borders are drawn after `draw()` and before the F1 panel and the
  mouse, so the panel and the cursor stay on top. Nothing is collected, measured or built
  while both are off (the panel object is created at the first F1 frame).
- **Which objects:** the engine reads `self.panel_manager` (the name Chokepoint and Highrise
  already use; found with `getattr` + `isinstance`, so a game with another name or none just
  gets no UI outlines and `Panel: -`). Declaring the attribute on `Application` would have
  made it `PanelManager | None` for every game's type checker. `PanelManager.current_objects()`
  lists the open panel, and `GameObject.children` is walked so labels inside a button are
  outlined too. Each object is outlined once, compared by identity: a child that is also a
  panel entry (the panel loader's `parent:` does both) shows under its panel key, any other
  child as `parent/child`. Skipped: inactive objects, objects without a size, and objects whose
  `shown` is false (a hidden `Tooltip` stays `active` with its old rect). Content an object
  owns without parenting it (a `ScrollingPanel` takes its targets out of the panel) is exposed
  through an optional `debug_objects()` returning (name, rect) pairs clipped to what is visible. The object under the
  mouse is the last drawn one that contains the mouse position, highlighted thicker with its
  name, position and size.
- **World sprites:** `Application.draw_debug_borders()` is a hook (no-op); a game outlines its
  own sprites with `Debug.draw_rect()`, `draw_circle()` and `draw_label()` (a shape outside the
  surface gets no label, a partly visible one a label moved onto the surface). Games that draw
  their UI by hand (The Hunted, Logic Games) have no panel manager: for them the hook is the way,
  the engine only adds the F1 panel. `draw_debug()` is
  unchanged and still runs only with F1 on, so existing overrides (Chokepoint's) work as before.
  Extra panel lines come from `Application.debug_lines()`.
- **Work time:** `FrameStats.begin_work()` right after the wait for the cap and `end_work()`
  after `_present()`, in the same window as the frame times. `clock.get_rawtime()` can't be
  used: since #25 the pacer's wait is part of it. The measurement needs no pacer, so it is the
  same on the web, where `clock.tick()` does the waiting before `begin_work()`; the browser's own
  time between frames (the `await`, compositing) is in the frame time but not in the work time.
- **Cost of the panel:** `DebugPanel` keeps the rendered panel while its lines are the same and
  refreshes the timing numbers every 0.25 s (so they can be read, and most frames are one blit).
  Labels are cached by text and color.
- **Browser:** the page script that already stops the browser's F11 now stops F1 (Chrome and
  Firefox open their help page over the game otherwise).
- **VSync** is not shown: the owner skipped it (#104).

## Consequences

`Debug.draw_frame_stats()` (added in #98, unreleased) is replaced by `DebugPanel`. The panel
is wider and taller than before (11 lines instead of 3 plus the game's own).
