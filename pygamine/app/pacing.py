"""Frame pacing: holds the main loop to a frame cap with steady frame times.

`pygame.time.Clock.tick()` and `tick_busy_loop()` work in whole milliseconds,
so a cap such as 144 or 165 lands on 6 ms and runs at about 166 fps, and
`tick()` also sleeps a little too long. `FramePacer` keeps a deadline in
fractional seconds instead: it sleeps most of the wait and spins for the last
`SPIN_MARGIN` seconds, so the cap is exact without a busy core (see
docs/decisions/0013-fps-limit-and-vsync.md for the measurements).
"""

from __future__ import annotations

import time
from collections.abc import Callable


def validate_fps_limit(fps: int | None) -> int | None:
    """Return `fps` if it is a valid frame cap: a positive integer, or None for
    no cap. Raises TypeError for anything that is not an int (a bool or a
    float included) and ValueError for zero or a negative number, so a typo
    never silently turns into "unlimited"."""
    if fps is None:
        return None
    if isinstance(fps, bool) or not isinstance(fps, int):
        raise TypeError(f"fps limit must be a positive int or None, got {fps!r}")
    if fps <= 0:
        raise ValueError(
            f"fps limit must be positive, got {fps}; pass None for no limit"
        )
    return fps


class FramePacer:
    """Waits at the end of each frame so frames start `1 / fps` seconds apart.

    The next deadline advances by one period per frame (no drift), but never
    falls behind "now": after a slow frame the pacer does not run a burst of
    fast frames to catch up."""

    # Seconds before the deadline where sleeping stops and spinning starts. It
    # covers how late a sleep can wake up; a bigger value burns more CPU.
    SPIN_MARGIN = 0.0015

    def __init__(
        self,
        clock: Callable[[], float] = time.perf_counter,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._clock = clock
        self._sleep = sleep
        self._fps = 0
        self._deadline = 0.0

    def tick(self, fps: int) -> None:
        """Ends a frame: waits until one period after the previous deadline.
        `fps` of 0 means no cap (no wait). A changed `fps` starts a new
        schedule from now."""
        if fps <= 0:
            self._fps = 0
            return
        now = self._clock()
        if fps != self._fps:
            self._fps = fps
            self._deadline = now
        self._deadline = max(self._deadline + 1 / fps, now)
        remaining = self._deadline - now
        if remaining > self.SPIN_MARGIN:
            self._sleep(remaining - self.SPIN_MARGIN)
        while self._clock() < self._deadline:
            pass
