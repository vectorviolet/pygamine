from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from time import perf_counter
from typing import Any, Callable, Iterable, NamedTuple

import pygame

from pygamine.ecs.components.component import DEFAULT_GAME_OBJECT_NAME


class _Window:
    """Values over a sliding time window, with a running sum and the maximum."""

    def __init__(self, seconds: float) -> None:
        self._seconds = seconds
        self._values: deque[tuple[float, float]] = deque()  # (time, value)
        self._sum = 0.0

    def add(self, now: float, value: float) -> None:
        self._values.append((now, value))
        self._sum += value
        self.prune(now)

    def prune(self, now: float) -> None:
        while self._values and now - self._values[0][0] > self._seconds:
            self._sum -= self._values.popleft()[1]

    @property
    def count(self) -> int:
        return len(self._values)

    @property
    def average(self) -> float | None:
        return self._sum / len(self._values) if self._values else None

    @property
    def worst(self) -> float | None:
        return max(value for _, value in self._values) if self._values else None


class FrameStats:
    """Frame times over a sliding window (the last second by default).

    `tick()` is called once per frame (`Application` does it) and records the
    time since the previous call, which includes the wait for the frame cap, so
    `fps` is the rate the player actually gets. `begin_work()` and `end_work()`
    bracket the part of the frame the game itself needs (events, update, draw,
    present) without that wait; `work_average_ms` shows how much room is left
    under the cap. The statistics are `None` until a time has been recorded
    (the first `tick()` only starts the clock)."""

    WINDOW_SECONDS = 1.0

    def __init__(
        self,
        window_seconds: float = WINDOW_SECONDS,
        clock: Callable[[], float] = perf_counter,
    ) -> None:
        assert window_seconds > 0, "window_seconds must be positive"
        self._clock = clock
        self._last: float | None = None
        self._frames = _Window(window_seconds)
        self._work = _Window(window_seconds)
        self._work_start: float | None = None

    def tick(self) -> None:
        """Ends the current frame and starts the next one."""
        now = self._clock()
        if self._last is not None:
            self._frames.add(now, (now - self._last) * 1000)
        self._last = now
        self._frames.prune(now)
        self._work.prune(now)

    def begin_work(self) -> None:
        """Starts timing the frame's own work (after the wait for the cap)."""
        self._work_start = self._clock()

    def end_work(self) -> None:
        """Records the time since `begin_work()` as this frame's work time."""
        assert self._work_start is not None, "end_work() without begin_work()"
        now = self._clock()
        self._work.add(now, (now - self._work_start) * 1000)
        self._work_start = None

    @property
    def frame_count(self) -> int:
        """Number of frames in the window."""
        return self._frames.count

    @property
    def average_ms(self) -> float | None:
        return self._frames.average

    @property
    def worst_ms(self) -> float | None:
        return self._frames.worst

    @property
    def work_average_ms(self) -> float | None:
        """Average work time per frame, without the wait for the frame cap."""
        return self._work.average

    @property
    def work_worst_ms(self) -> float | None:
        return self._work.worst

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

    def work_lines(self) -> list[str]:
        """The text for the work time: average and worst, without the wait."""
        average, worst = self.work_average_ms, self.work_worst_ms
        if average is None or worst is None:
            return ["Work avg: - ms", "Work worst: - ms"]
        return [f"Work avg: {average:.2f} ms", f"Work worst: {worst:.2f} ms"]


class DebugObject(NamedTuple):
    """An active UI object the borders (F2) outline: its name and a copy of its
    rect from the frame it was collected in."""

    name: str
    rect: pygame.Rect


class DebugPanel:
    """The engine's F1 panel, top-right. It keeps the rendered panel while its
    text does not change, and refreshes the timing numbers `REFRESH_SECONDS`
    apart (so they are readable, and the panel is mostly a single blit)."""

    REFRESH_SECONDS = 0.25

    def __init__(self, clock: Callable[[], float] = perf_counter) -> None:
        self._clock = clock
        self._timing: list[str] = []
        self._timing_at = float("-inf")
        self._key: tuple[str, ...] = ()
        self._surface: pygame.Surface | None = None

    def draw(
        self, surface: pygame.Surface, stats: FrameStats, lines: Sequence[str]
    ) -> None:
        """Draws the timing lines of `stats`, then `lines` (an entry with
        newlines becomes several lines)."""
        now = self._clock()
        if now - self._timing_at >= self.REFRESH_SECONDS:
            self._timing = stats.lines() + stats.work_lines()
            self._timing_at = now
        key = (*self._timing, *(part for line in lines for part in line.split("\n")))
        if self._surface is None or key != self._key:
            self._surface = self._render(key)
            self._key = key
        left = surface.get_width() - Debug.MARGIN - self._surface.get_width()
        surface.blit(self._surface, (left, Debug.MARGIN))

    @staticmethod
    def _render(lines: Sequence[str]) -> pygame.Surface:
        font = Debug.get_font()
        rendered = [font.render(line, Debug.ANTIALIAS, "white") for line in lines]
        line_height = font.get_linesize()
        width = max(line.get_width() for line in rendered)
        height = line_height * len(rendered)
        panel = pygame.Surface(
            (width + Debug.PADDING * 2, height + Debug.PADDING * 2), pygame.SRCALPHA
        )
        panel.fill((*Debug.BACKGROUND_COLOR, Debug.ALPHA))
        pygame.draw.rect(
            panel, Debug.BORDER_COLOR, panel.get_rect(), Debug.BORDER_WIDTH
        )
        y = Debug.PADDING
        for line in rendered:
            panel.blit(line, (Debug.PADDING, y))
            y += line_height
        return panel


class Debug:
    """The debug overlays.

    F1: `Application` draws the engine's panel (timing, window, panel and
    version info, plus the lines of `Application.debug_lines()`) at the
    top-right of the canvas by itself, for every game, after the game's own
    `draw_debug()`. A game's `draw_debug()` override keeps drawing its info
    panel with `Debug.draw()` as before; give it a font from `Debug.get_font()`
    instead of creating one every frame.

    F2: `Application` outlines the active objects of the current panel and
    labels the one under the mouse; a game outlines its own world sprites in
    `Application.draw_debug_borders()` with `draw_rect()`, `draw_circle()` and
    `draw_label()`, so every game looks the same.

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

    LABEL_FONT_SIZE = 16
    LABEL_CACHE_SIZE = 256
    GIZMO_COLOR = (0, 255, 120)  # the outline of an object or sprite
    HOVER_COLOR = (255, 220, 0)  # the object under the mouse

    _fonts: dict[tuple[str | None, int, bool], pygame.font.Font] = {}
    _labels: dict[tuple[str, tuple[int, ...]], pygame.Surface] = {}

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
        """Forgets the cached fonts (and the labels rendered with them); call
        it after `pygame.font.quit()`."""
        Debug._fonts.clear()
        Debug._labels.clear()

    # region Borders (F2)

    @staticmethod
    def collect_objects(items: Iterable[tuple[str, Any]]) -> list[DebugObject]:
        """The objects with a visible rect among `items` (name, object pairs,
        e.g. `PanelManager.current_objects()`) and their children, in draw
        order, each once. A panel entry is named by its key; a child that is not
        a panel entry itself is named `parent/child` (its type when it has no
        name). Skipped: inactive objects, objects with no size, and objects
        whose `shown` is false (a hidden `Tooltip` keeps its rect and
        `active`). An object may expose content it owns without parenting it
        with `debug_objects()`, a list of (name, rect) pairs already clipped to
        what is visible (`ScrollingPanel` does)."""
        entries = list(items)
        seen = {id(obj) for _, obj in entries}  # a panel entry is walked as itself
        found: list[DebugObject] = []
        for name, obj in entries:
            Debug._collect(name, obj, found, seen)
        return found

    @staticmethod
    def _collect(name: str, obj: Any, found: list[DebugObject], seen: set[int]) -> None:
        rect = getattr(obj, "rect", None)
        if not isinstance(rect, pygame.Rect) or not getattr(obj, "active", True):
            return
        if not getattr(obj, "shown", True):
            return
        if rect.width > 0 and rect.height > 0:
            found.append(DebugObject(name, rect.copy()))
        owned = getattr(obj, "debug_objects", None)
        if owned is not None:
            for owned_name, owned_rect in owned():
                found.append(DebugObject(f"{name}/{owned_name}", owned_rect.copy()))
        for child in getattr(obj, "children", ()):
            if id(child) in seen:
                continue  # a panel entry, or already reached through another parent
            seen.add(id(child))
            child_name = child.name if child.name != DEFAULT_GAME_OBJECT_NAME else None
            Debug._collect(
                f"{name}/{child_name or type(child).__name__}", child, found, seen
            )

    @staticmethod
    def object_at(
        objects: Sequence[DebugObject], position: tuple[float, float]
    ) -> DebugObject | None:
        """The topmost (last drawn) object under `position`, if any."""
        for obj in reversed(objects):
            if obj.rect.collidepoint(position):
                return obj
        return None

    @staticmethod
    def draw_borders(
        surface: pygame.Surface,
        objects: Sequence[DebugObject],
        hovered: DebugObject | None,
    ) -> None:
        """Outlines `objects`; `hovered` is drawn thicker and labeled with its
        name, position and size."""
        for obj in objects:
            if obj is not hovered:
                Debug.draw_rect(surface, obj.rect)
        if hovered is not None:
            r = hovered.rect
            label = f"{hovered.name} ({r.x}, {r.y}) {r.width}x{r.height}"
            Debug.draw_rect(surface, r, Debug.HOVER_COLOR, label, 2)

    @staticmethod
    def draw_rect(
        surface: pygame.Surface,
        rect: pygame.typing.RectLike,
        color: pygame.typing.ColorLike = GIZMO_COLOR,
        label: str | None = None,
        width: int = 1,
    ) -> None:
        """Outlines `rect`, with `label` above it (below it when there is no
        room above). No label when `rect` is outside `surface`; a partly visible
        one keeps it, moved onto the surface. For a game's
        `draw_debug_borders()`."""
        rect = pygame.Rect(rect)
        pygame.draw.rect(surface, color, rect, width)
        if label is not None and rect.colliderect(surface.get_rect()):
            text = Debug._label_surface(label, color)
            above = text.get_rect(bottomleft=rect.topleft)
            if above.top < 0:
                above.topleft = rect.bottomleft
            Debug._blit_label(surface, text, above)

    @staticmethod
    def draw_circle(
        surface: pygame.Surface,
        center: tuple[float, float],
        radius: float,
        color: pygame.typing.ColorLike = GIZMO_COLOR,
        label: str | None = None,
        width: int = 1,
    ) -> None:
        """Outlines a circle, with `label` above it (no label when it is
        outside `surface`). For a game's `draw_debug_borders()`."""
        pygame.draw.circle(surface, color, center, radius, width)
        bounds = pygame.Rect(0, 0, 2 * radius, 2 * radius)
        bounds.center = (round(center[0]), round(center[1]))
        if label is not None and bounds.colliderect(surface.get_rect()):
            text = Debug._label_surface(label, color)
            area = text.get_rect(midbottom=(center[0], center[1] - radius))
            if area.top < 0:
                area.midtop = (center[0], center[1] + radius)
            Debug._blit_label(surface, text, area)

    @staticmethod
    def draw_label(
        surface: pygame.Surface,
        text: str,
        position: tuple[float, float],
        color: pygame.typing.ColorLike = GIZMO_COLOR,
    ) -> None:
        """Draws `text` with its top-left corner at `position`, moved if need be to
        stay on `surface`."""
        label = Debug._label_surface(text, color)
        Debug._blit_label(surface, label, label.get_rect(topleft=position))

    @staticmethod
    def _blit_label(
        surface: pygame.Surface, label: pygame.Surface, area: pygame.Rect
    ) -> None:
        area.clamp_ip(surface.get_rect())
        surface.blit(label, area)

    @staticmethod
    def _label_surface(text: str, color: pygame.typing.ColorLike) -> pygame.Surface:
        """The rendered label, kept while it is drawn again (a hovered object's
        label does not change from frame to frame)."""
        key = (text, tuple(pygame.Color(color)))
        label = Debug._labels.get(key)
        if label is None:
            if len(Debug._labels) >= Debug.LABEL_CACHE_SIZE:
                Debug._labels.clear()
            glyphs = Debug.get_font(size=Debug.LABEL_FONT_SIZE).render(
                text, Debug.ANTIALIAS, color
            )
            label = pygame.Surface(
                (glyphs.get_width() + 6, glyphs.get_height() + 2), pygame.SRCALPHA
            )
            label.fill((*Debug.BACKGROUND_COLOR, 200))
            label.blit(glyphs, (3, 1))
            Debug._labels[key] = label
        return label

    # endregion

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
