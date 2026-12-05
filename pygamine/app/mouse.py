from __future__ import annotations

import logging
import time
from collections.abc import Mapping
from os import PathLike
from typing import NamedTuple

import pygame

from pygamine import web
from pygamine.ecs.game_object import GameObject


logger = logging.getLogger(__name__)

# `Mouse._applied` before the OS cursor was touched; matches no real key.
_UNKNOWN: tuple[int, str, float] = (-1, "", 0.0)

# Chrome ignores a CSS cursor image larger than this per side and shows the
# default arrow instead, so the web cursor is clamped to it.
MAX_WEB_CURSOR_SIZE = 128

# Seconds between two looks at the canvas's displayed size on the web. A
# fullscreen toggle or a page resize changes it without any pygame event, so
# `update()` polls it; this keeps the JS calls to a couple per second.
_DISPLAY_POLL_SECONDS = 0.5


class _CursorState(NamedTuple):
    """One named cursor state: the image and hotspot, in design pixels."""

    image: pygame.Surface
    hotspot: tuple[int, int]


class Mouse:
    """Mouse position and the game's cursor.

    Two ways to show a custom cursor:

    - Hardware cursor (`set_cursors()` + `set_cursor_state()`): the operating
      system draws it, so it never lags a frame behind the mouse and survives a
      stalled game loop. Use this by default.
    - Software cursor (`set_cursor_image()`): a `GameObject` drawn by `draw()`
      at the mouse position. Use it when the cursor must be animated, rotated
      or composited into the frame.

    The hardware cursor works on the web too (SDL turns it into a CSS cursor),
    scaled by the size the canvas is displayed at; the software path is only
    the fallback when the browser refuses it (see `set_cursors()`).
    """

    def __init__(self, tile_size=None) -> None:
        self.position: tuple[float, float] = (0, 0)
        self.tile_size = tile_size
        self.cursor: GameObject | None = None
        # physical (real OS window) -> logical (game's design resolution)
        # factor; Application keeps this in sync whenever the actual window
        # size changes, since the game always thinks in logical coordinates.
        # Assigning it also rebuilds the hardware cursor for the new size.
        self._scale = (1.0, 1.0)
        # physical-pixel offset of the letterboxed content rect's top-left
        # corner, when Application.fixed_aspect is True and the display's
        # aspect ratio doesn't match the design resolution (e.g. a 4:3 game
        # fullscreened on a 16:9 monitor) -- (0, 0) otherwise, a no-op.
        self.offset = (0.0, 0.0)

        self._visible = True
        # named cursor states, see set_cursors()
        self._states: dict[str, _CursorState] = {}
        self._state: str | None = None
        self._integer_scale = False
        self._native_size = False
        self._software = False
        # hardware cursors built for `_built_factor`, by state name
        self._cursor_cache: dict[str, pygame.cursors.Cursor] = {}
        self._built_factor = 1.0
        # web only: displayed canvas size / canvas size, see
        # web.canvas_display_ratio(); always 1.0 on desktop
        self._display_ratio = 1.0
        self._next_display_poll = 0.0
        # what the OS cursor shows: (generation, state, factor) of the last
        # custom cursor set, None for the system arrow, _UNKNOWN before any
        # call. The generation changes with every set_cursors().
        self._applied: tuple[int, str, float] | None = _UNKNOWN
        self._generation = 0

        if self.tile_size:
            self.tile_pos = (0, 0)

    def set_cursor_visible(self, value: bool = True) -> None:
        """Show or hide the cursor, a software named state included. `True`
        shows the game's cursor again: the active named state, or the system
        cursor when there is none. An instance method: it needs the
        Mouse to know which cursor path is active."""
        self._visible = value
        self._apply_visibility()

    @property
    def scale(self) -> tuple[float, float]:
        return self._scale

    @scale.setter
    def scale(self, value: tuple[float, float]) -> None:
        self._scale = value
        self._read_display_ratio()
        self._refresh_cursor()

    @property
    def cursor_state(self) -> str | None:
        """The active named cursor state, or None for the system cursor."""
        return self._state

    @property
    def cursor_scale_factor(self) -> float:
        """Screen pixels per design pixel (the inverse of `scale`): 1.0 when
        the window is as large as the design resolution, 2.0 when twice as
        large. When x and y differ the smaller factor is used, so a cursor is
        never stretched. Honors `integer_scale` and `native_size`. On the web
        the page scales the canvas with CSS and the cursor image is in CSS
        pixels, so the factor includes the canvas's displayed size over its
        internal size (`web.canvas_display_ratio()`) *before* `integer_scale`
        rounds it (so the result is still a whole number), and `native_size`
        means the image's own size relative to the game, i.e. just that
        ratio."""
        if self._native_size:
            return self._display_ratio
        scale_x, scale_y = self._scale
        factor = min(1.0 / scale_x, 1.0 / scale_y) * self._display_ratio
        if self._integer_scale:
            factor = float(max(1, int(factor + 0.5)))
        return factor

    def set_cursors(
        self,
        states: Mapping[
            str, tuple[pygame.Surface | str | PathLike[str], tuple[int, int]]
        ],
        *,
        integer_scale: bool = False,
        native_size: bool = False,
        software: bool | None = None,
        initial: str | None = None,
    ) -> None:
        """Define the named cursor states, replacing any set before.

        `states` maps a name to `(image, hotspot)`. The image is a surface or
        a path to load; the hotspot is the pixel of the image that is the
        click point. Both are in design-resolution pixels.

        The hardware cursor is in screen pixels, so the image and hotspot are
        scaled by the window's scale factor (`cursor_scale_factor`) with
        nearest-neighbor (`pygame.transform.scale`), and rebuilt whenever
        Application updates `scale` (resize, fullscreen, F11 window modes).
        So the cursor keeps its size relative to the game at any window size.

        - Default: the factor is fractional. The size is rounded to whole
          pixels (at least 1x1) and the hotspot is rounded the same way, so
          the click point can be off by up to half a screen pixel.
        - `integer_scale=True`: the factor is rounded to a whole number (at
          least 1), so pixel art keeps uniform pixels; the cursor then steps
          in size instead of tracking the window exactly.
        - `native_size=True`: never scale with the window; the image is used
          as given. On the web "as given" is relative to the game: one image
          pixel is one canvas pixel, so the displayed-size ratio below still
          applies.

        `software=None` picks the hardware cursor, on the web too (SDL turns
        it into a CSS cursor of the canvas). `software=True` forces the
        software path: `draw()` blits the state's image at the mouse position
        minus the hotspot, at design size, and the system cursor is hidden.

        On the web the page scales the canvas with CSS (e.g. a 1920 px canvas
        shown 960 px wide in an itch.io embed) and a cursor image is in CSS
        pixels, so the factor is also multiplied by the displayed canvas size
        over its internal size (`web.canvas_display_ratio()`), and the cursor
        is clamped to `MAX_WEB_CURSOR_SIZE` (128) px per side, the largest
        Chrome accepts, with the hotspot scaled in proportion. The displayed
        size is read when `scale` or the states change and polled twice a
        second in `update()` (a fullscreen toggle fires no pygame event).

        `initial` names the state to activate right away; otherwise the
        system cursor stays until `set_cursor_state()`.

        Raises ValueError, leaving the old states untouched, for an empty
        mapping, a hotspot outside its image, or an unknown `initial`. An
        image path that can't be loaded raises `pygame.error`.

        The hardware cursor is applied once the display exists (`update()`
        retries until then). If the OS refuses it (`pygame.error`), this
        Mouse logs a warning and uses the software path from then on."""
        if not states:
            raise ValueError("set_cursors() needs at least one state")
        loaded: dict[str, _CursorState] = {}
        for name, (image, hotspot) in states.items():
            surface = (
                image if isinstance(image, pygame.Surface) else pygame.image.load(image)
            )
            hot_x, hot_y = hotspot
            if not (
                0 <= hot_x < surface.get_width() and 0 <= hot_y < surface.get_height()
            ):
                raise ValueError(
                    f"cursor state {name!r}: hotspot {hotspot} is outside the "
                    f"{surface.get_width()}x{surface.get_height()} image"
                )
            loaded[name] = _CursorState(surface, (int(hot_x), int(hot_y)))
        if initial is not None and initial not in loaded:
            raise ValueError(f"unknown initial cursor state {initial!r}")

        self._states = loaded
        self._integer_scale = integer_scale
        self._native_size = native_size
        self._software = bool(software)
        self._read_display_ratio()
        self._cursor_cache = {}
        self._generation += 1
        self._state = initial
        self._refresh_cursor()

    def set_cursor_state(self, name: str | None) -> None:
        """Switch to the named cursor state; `None` goes back to the system
        cursor. The OS is only told when the state or the scale changed.
        Raises ValueError for a name `set_cursors()` didn't define."""
        if name is not None and name not in self._states:
            raise ValueError(
                f"unknown cursor state {name!r}; defined: {sorted(self._states)}"
            )
        self._state = name
        self._refresh_cursor()

    def _read_display_ratio(self) -> None:
        """Re-read the canvas's displayed size. Only on the web, and only when a
        hardware cursor is defined (the software path draws in the frame)."""
        if web.is_web() and self._states and not self._software:
            self._display_ratio = web.canvas_display_ratio()

    def _build_cursor(self, state: _CursorState) -> pygame.cursors.Cursor:
        factor = self._built_factor
        image = state.image
        hot_x, hot_y = state.hotspot
        width, height = image.get_size()
        size = (max(1, round(width * factor)), max(1, round(height * factor)))
        if web.is_web() and max(size) > MAX_WEB_CURSOR_SIZE:
            # the factor that brings the longer side to the cap
            factor *= MAX_WEB_CURSOR_SIZE / max(size)
            size = (
                max(1, min(MAX_WEB_CURSOR_SIZE, round(width * factor))),
                max(1, min(MAX_WEB_CURSOR_SIZE, round(height * factor))),
            )
        if size != (width, height):
            image = pygame.transform.scale(image, size)
            hot_x = min(size[0] - 1, round(hot_x * factor))
            hot_y = min(size[1] - 1, round(hot_y * factor))
        return pygame.cursors.Cursor((hot_x, hot_y), image)

    def _apply_visibility(self) -> None:
        """The one place that decides whether the OS cursor is shown: only
        when the game wants a cursor and the software path isn't drawing one."""
        software_drawing = self._software and self._state is not None
        pygame.mouse.set_visible(self._visible and not software_drawing)

    def _refresh_cursor(self) -> None:
        """Make the OS cursor (image and visibility) match the active state,
        the path (hardware or software) and the current scale, calling
        `pygame.mouse.set_cursor` only when something changed. The hardware
        cursor waits for the display; if creating or setting one fails, this
        Mouse switches to the software path for good (with a warning)."""
        if not self._states:
            return
        if not self._software:
            if not pygame.display.get_init():
                return  # update() applies it once the display exists
            try:
                self._apply_hardware_cursor()
            except pygame.error as error:
                logger.warning(
                    "Hardware cursor unavailable (%s); using the software cursor",
                    error,
                )
                self._software = True
        if self._software and self._applied not in (None, _UNKNOWN):
            # left the hardware path: don't keep a stale game image on the OS
            # cursor. Only reached with a real display (a custom cursor was set).
            pygame.mouse.set_cursor(pygame.cursors.Cursor(pygame.SYSTEM_CURSOR_ARROW))
            self._applied = None
        self._apply_visibility()

    def _apply_hardware_cursor(self) -> None:
        name = self._state
        factor = self.cursor_scale_factor
        if factor != self._built_factor:
            self._built_factor = factor
            self._cursor_cache = {}
        key = None if name is None else (self._generation, name, factor)
        if key == self._applied or (key is None and self._applied == _UNKNOWN):
            return  # nothing changed, or the untouched system cursor stays
        if name is None:
            pygame.mouse.set_cursor(pygame.cursors.Cursor(pygame.SYSTEM_CURSOR_ARROW))
        else:
            cursor = self._cursor_cache.get(name)
            if cursor is None:
                cursor = self._build_cursor(self._states[name])
            pygame.mouse.set_cursor(cursor)
            self._cursor_cache[name] = cursor
        self._applied = key

    def set_cursor_image(self, image) -> None:
        """Software cursor: a `GameObject` drawn at the mouse position. See
        `set_cursors()` for the hardware cursor."""
        self.cursor = image

    def update(self) -> None:
        if web.is_web() and self._states and not self._software:
            now = time.monotonic()
            if now >= self._next_display_poll:
                self._next_display_poll = now + _DISPLAY_POLL_SECONDS
                self._read_display_ratio()
        self._refresh_cursor()  # applies a cursor that waited for the display
        raw_x, raw_y = pygame.mouse.get_pos()
        scale_x, scale_y = self.scale
        offset_x, offset_y = self.offset
        self.position = ((raw_x - offset_x) * scale_x, (raw_y - offset_y) * scale_y)

        if self.tile_size:
            self.tile_pos = (
                self.position[0] // self.tile_size,
                self.position[1] // self.tile_size,
            )

        if self.cursor:
            self.cursor.rect.set_position(self.position)

    def draw(self, window: pygame.Surface) -> None:
        if self._software and self._state is not None and self._visible:
            state = self._states[self._state]
            window.blit(
                state.image,
                (
                    self.position[0] - state.hotspot[0],
                    self.position[1] - state.hotspot[1],
                ),
            )
        if self.cursor:
            self.cursor.draw(window)

    def info(self) -> tuple:
        return "Mouse Info:", {
            "pos": self.position,
            "tile_pos": self.tile_pos if self.tile_size else None,
        }
