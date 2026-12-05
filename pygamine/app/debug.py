from __future__ import annotations

from collections import deque
from time import perf_counter
from typing import Callable, Iterable

import pygame


class FrameStats:
    """Frame times over a sliding window (the last second by default).

    `tick()` is called once per frame (`Application` does it) and records the
    time since the previous call, which includes the wait for the frame cap, so
    `fps` is the rate the player actually gets. The statistics are `None`
    until a frame time has been recorded (the first `tick()` only starts the
    clock)."""

    WINDOW_SECONDS = 1.0

    def __init__(
        self,
        window_seconds: float = WINDOW_SECONDS,
        clock: Callable[[], float] = perf_counter,
    ) -> None:
        assert window_seconds > 0, "window_seconds must be positive"
        self._window = window_seconds
        self._clock = clock
        self._last: float | None = None
        self._frames: deque[tuple[float, float]] = deque()  # (end time, ms)
        self._sum_ms = 0.0

    def tick(self) -> None:
        """Ends the current frame and starts the next one."""
        now = self._clock()
        if self._last is not None:
            frame_ms = (now - self._last) * 1000
            self._frames.append((now, frame_ms))
            self._sum_ms += frame_ms
        self._last = now
        while self._frames and now - self._frames[0][0] > self._window:
            self._sum_ms -= self._frames.popleft()[1]

    @property
    def frame_count(self) -> int:
        """Number of frames in the window."""
        return len(self._frames)

    @property
    def average_ms(self) -> float | None:
        if not self._frames:
            return None
        return self._sum_ms / len(self._frames)

    @property
    def worst_ms(self) -> float | None:
        if not self._frames:
            return None
        return max(ms for _, ms in self._frames)

    @property
    def fps(self) -> float | None:
        average = self.average_ms
        if not average:
            return None
        return 1000 / average

    def lines(self) -> list[str]:
        """The text the overlay shows: FPS, average and worst frame time."""
        average, worst, fps = self.average_ms, self.worst_ms, self.fps
        if average is None or worst is None or fps is None:
            return ["FPS: -", "Frame avg: - ms", "Frame worst: - ms"]
        return [
            f"FPS: {fps:.0f}",
            f"Frame avg: {average:.2f} ms",
            f"Frame worst: {worst:.2f} ms",
        ]


class Debug:
    """The F1 debug overlay.

    `Application` draws the frame statistics panel (FPS, average and worst
    frame time over the last second, from `Application.frame_stats`) at the
    top-right of the canvas by itself, for every game. A game's own
    `draw_debug()` override keeps drawing its info panel with `Debug.draw()`
    as before; give it a font from `Debug.get_font()` instead of creating one
    every frame.

    The FPS counter of the NVIDIA and Steam overlays shows N/A for pygame-ce
    desktop games: frames are presented through SDL's window surface, not a
    DirectX/OpenGL/Vulkan swap chain, so those overlays never see a frame.
    This panel is the in-game FPS readout."""

    FONT_SIZE = 20
    BORDER_COLOR = "white"
    BORDER_WIDTH = 2
    PADDING = 10
    MARGIN = 10
    ALPHA = 150
    ANTIALIAS = True
    BACKGROUND_COLOR = (0, 0, 0)

    _fonts: dict[tuple[str | None, int, bool], pygame.font.Font] = {}

    @staticmethod
    def get_font(
        name: str | None = None, size: int = FONT_SIZE, system: bool = False
    ) -> pygame.font.Font:
        """A font created once per (name, size, system) and reused: creating
        one (`SysFont` scans the installed fonts) every frame is slow. With
        `system=False` `name` is a font file path (`None`: pygame's default
        font); with `system=True` it is a system font name, e.g. "Consolas". A cached font that `pygame.quit()` made unusable
        is created again."""
        key = (name, size, system)
        font = Debug._fonts.get(key)
        if font is not None:
            try:
                font.get_height()  # raises once pygame.font has been quit
            except pygame.error:
                font = None
        if font is None:
            if system:
                font = pygame.font.SysFont(name, size)
            else:
                font = pygame.font.Font(name, size)
            Debug._fonts[key] = font
        return font

    @staticmethod
    def clear_font_cache() -> None:
        """Forgets the cached fonts; call it after `pygame.font.quit()`."""
        Debug._fonts.clear()

    @staticmethod
    def draw_frame_stats(surface: pygame.Surface, stats: FrameStats) -> None:
        """Draws the frame statistics panel at the top-right of `surface`."""
        font = Debug.get_font()
        lines = [font.render(line, Debug.ANTIALIAS, "white") for line in stats.lines()]
        width = max(line.get_width() for line in lines)
        height = sum(line.get_height() for line in lines)
        panel_width = width + Debug.PADDING * 2
        left = surface.get_width() - Debug.MARGIN - panel_width
        background = pygame.Surface((panel_width, height + Debug.PADDING * 2))
        background.fill(Debug.BACKGROUND_COLOR)
        background.set_alpha(Debug.ALPHA)
        surface.blit(background, (left, Debug.MARGIN))
        pygame.draw.rect(
            surface,
            Debug.BORDER_COLOR,
            (left, Debug.MARGIN, panel_width, height + Debug.PADDING * 2),
            Debug.BORDER_WIDTH,
        )
        y = Debug.MARGIN + Debug.PADDING
        for line in lines:
            surface.blit(line, (left + Debug.PADDING, y))
            y += line.get_height()

    @staticmethod
    def draw(surface: pygame.Surface, font: pygame.font.Font, debug_info) -> None:
        debug_lines = Debug.get_debug_lines(debug_info)
        debug_surfaces = [
            font.render(line, Debug.ANTIALIAS, "white") for line in debug_lines
        ]
        width = max(surface.get_width() for surface in debug_surfaces)
        height = sum(surface.get_height() for surface in debug_surfaces)

        Debug.draw_debug_background(surface, width, height)
        Debug.draw_debug_border(surface, width, height)
        Debug.draw_debug_text(surface, debug_surfaces)

    @staticmethod
    def get_debug_lines(debug_info) -> Iterable[str]:
        yield "DEBUG MODE"
        yield "==============================="
        for source, info in debug_info:
            yield source
            for key, value in info.items():
                yield f"{key}: {value}"
            yield ""

    @staticmethod
    def draw_debug_background(surface: pygame.Surface, width: int, height: int) -> None:
        debug_background = pygame.Surface(
            (width + Debug.PADDING * 2, height + Debug.PADDING * 2)
        )
        debug_background.fill(Debug.BACKGROUND_COLOR)
        debug_background.set_alpha(Debug.ALPHA)
        surface.blit(debug_background, (Debug.MARGIN, Debug.MARGIN))

    @staticmethod
    def draw_debug_border(surface: pygame.Surface, width: int, height: int) -> None:
        pygame.draw.rect(
            surface,
            Debug.BORDER_COLOR,
            (
                Debug.MARGIN - Debug.BORDER_WIDTH,
                Debug.MARGIN - Debug.BORDER_WIDTH,
                width + Debug.PADDING * 2 + Debug.BORDER_WIDTH,
                height + Debug.PADDING * 2 + Debug.BORDER_WIDTH,
            ),
            Debug.BORDER_WIDTH,
        )

    @staticmethod
    def draw_debug_text(
        surface: pygame.Surface, debug_surfaces: list[pygame.Surface]
    ) -> None:
        x, y = Debug.MARGIN + Debug.PADDING, Debug.MARGIN + Debug.PADDING
        for debug_surface in debug_surfaces:
            surface.blit(debug_surface, (x, y))
            y += debug_surface.get_height()
