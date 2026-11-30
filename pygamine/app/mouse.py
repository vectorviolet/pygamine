from __future__ import annotations

from collections.abc import Mapping
from os import PathLike
from typing import NamedTuple

import pygame

from pygamine import web
from pygamine.ecs.game_object import GameObject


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

    On the web the named states fall back to a software path automatically
    (see `set_cursors()`), so one API works everywhere.
    """

    # Shared by every Mouse: the OS cursor is one global thing.
    _visible = True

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

        # named cursor states, see set_cursors()
        self._states: dict[str, _CursorState] = {}
        self._state: str | None = None
        self._integer_scale = False
        self._native_size = False
        self._software = False
        # hardware cursors built for `_built_factor`, by state name
        self._cursor_cache: dict[str, pygame.cursors.Cursor] = {}
        self._built_factor = 1.0
        # what the OS cursor currently shows: (state, factor), None = unknown
        self._applied: tuple[str, float] | None = None

        if self.tile_size:
            self.tile_pos = (0, 0)

    @classmethod
    def set_cursor_visible(cls, value: bool = True) -> None:
        """Show or hide the cursor, a software named state included. `True`
        shows the game's cursor again: the active named state, or the system
        cursor when there is none. Works on the class or an instance."""
        cls._visible = value
        pygame.mouse.set_visible(value)

    @property
    def scale(self) -> tuple[float, float]:
        return self._scale

    @scale.setter
    def scale(self, value: tuple[float, float]) -> None:
        self._scale = value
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
        never stretched. Honors `integer_scale` and `native_size`."""
        if self._native_size:
            return 1.0
        scale_x, scale_y = self._scale
        factor = min(1.0 / scale_x, 1.0 / scale_y)
        if self._integer_scale:
            return float(max(1, int(factor + 0.5)))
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
        - `native_size=True`: never scale; the image is used as given.

        `software=None` picks the path: the hardware cursor on desktop, and on
        the web (where color cursor support is not verified) the software
        path: `draw()` blits the state's image at the mouse position minus the
        hotspot, at design size, and the system cursor is hidden. `True` or
        `False` forces one.

        `initial` names the state to activate right away; otherwise the
        system cursor stays until `set_cursor_state()`.

        Raises ValueError, leaving the old states untouched, for an empty
        mapping, a hotspot outside its image, or an unknown `initial`. An
        image path that can't be loaded raises `pygame.error`."""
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
        self._software = web.is_web() if software is None else software
        self._cursor_cache = {}
        self._applied = None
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

    def _build_cursor(self, state: _CursorState) -> pygame.cursors.Cursor:
        factor = self._built_factor
        image = state.image
        hot_x, hot_y = state.hotspot
        if factor != 1.0:
            width, height = image.get_size()
            size = (max(1, round(width * factor)), max(1, round(height * factor)))
            image = pygame.transform.scale(image, size)
            hot_x = min(size[0] - 1, round(hot_x * factor))
            hot_y = min(size[1] - 1, round(hot_y * factor))
        return pygame.cursors.Cursor((hot_x, hot_y), image)

    def _refresh_cursor(self) -> None:
        """Make the OS cursor match the active state and the current scale,
        calling `pygame.mouse.set_cursor` only when either changed."""
        if not self._states:
            return
        name = self._state
        if self._software:
            # draw() shows the image; keep the OS cursor out of the way while
            # a state is active (the game's own hide request stays in force).
            if self._visible:
                pygame.mouse.set_visible(name is None)
            return
        factor = self.cursor_scale_factor
        if factor != self._built_factor:
            self._built_factor = factor
            self._cursor_cache = {}
            self._applied = None
        key = None if name is None else (name, factor)
        if key == self._applied:
            return
        if name is None:
            pygame.mouse.set_cursor(pygame.cursors.Cursor(pygame.SYSTEM_CURSOR_ARROW))
        else:
            cursor = self._cursor_cache.get(name)
            if cursor is None:
                cursor = self._build_cursor(self._states[name])
                self._cursor_cache[name] = cursor
            pygame.mouse.set_cursor(cursor)
        self._applied = key

    def set_cursor_image(self, image) -> None:
        """Software cursor: a `GameObject` drawn at the mouse position. See
        `set_cursors()` for the hardware cursor."""
        self.cursor = image

    def update(self) -> None:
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
