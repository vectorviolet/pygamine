"""The small version label in the bottom-right corner of a game's menus.

Small, low-contrast text with a margin from the corner. Off by default: a
game opts in with `app.version_label.enabled = True` (typically from its
settings, default on) and calls `app.version_label.draw(app.window)` in its
menu screens only, never in gameplay. `Application` owns one
(`Application.version_label`).

The text is `game_version()` ("v1.1.0", or "v1.1.0-dev" from source), read
once, the first time the label is drawn while enabled. The font is rendered at
its final pixel size on the canvas (no bitmap scaling), so it stays crisp at
any canvas size. `ui_scale` multiplies the font size and the margin; a game
sets it to its own UI scale. The label sits in the bottom margin, below the
bottom-center notice slot's pill (`PillStyle.bottom_margin`); at a large
`ui_scale` the font shrinks until it still fits under the pill, and a game draws
it before the notice, which `Application` draws last, so a notice is never
covered by it.
"""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass
from pathlib import Path

import pygame

from pygamine.assets.version import game_version
from pygamine.util.blend import alpha_blit_flag
from pygamine.app.notice import PillStyle


@dataclass(frozen=True)
class VersionLabelStyle:
    """How the label looks. Immutable: restyle by assigning a new one."""

    font_file: str | Path | None = None  # None: pygame's default font
    font_size: int = 16  # at ui_scale 1
    color: tuple[int, int, int] = (200, 200, 200)
    opacity: int = 110  # 0-255; low on purpose
    margin: int = 8  # from the screen's right and bottom edges, at ui_scale 1
    antialias: bool = True  # False: hard-edged, pixel-crisp text (for pixel art)


class VersionLabel:
    """Draws the game's version bottom-right. `enabled` is the runtime switch."""

    def __init__(self, style: VersionLabelStyle | None = None) -> None:
        self.enabled = False
        self.style: VersionLabelStyle = (
            style if style is not None else VersionLabelStyle()
        )
        self._ui_scale = 1.0
        self._text: str | None = None
        self._image: pygame.Surface | None = None
        self._image_source: tuple[str, VersionLabelStyle, float] | None = None

    @property
    def ui_scale(self) -> float:
        """Multiplies the font size and the margin (1.0 by default)."""
        return self._ui_scale

    @ui_scale.setter
    def ui_scale(self, value: float) -> None:
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"ui_scale must be finite and positive, got {value!r}")
        self._ui_scale = value

    @property
    def text(self) -> str:
        """The label's text; reads the version on first use."""
        if self._text is None:
            self._text = game_version()
        return self._text

    def _margin(self) -> int:
        return round(self.style.margin * self._ui_scale)

    def _render(self) -> pygame.Surface:
        text = self.text
        source = (text, self.style, self._ui_scale)
        if self._image is None or self._image_source != source:
            style = self.style
            size = max(1, round(style.font_size * self._ui_scale))
            margin = self._margin()
            image = pygame.font.Font(style.font_file, size).render(
                text, style.antialias, style.color
            )
            # Never taller than the room under the notice pill: shrink the font.
            while size > 1 and margin + image.get_height() >= PillStyle().bottom_margin:
                size -= 1
                image = pygame.font.Font(style.font_file, size).render(
                    text, style.antialias, style.color
                )
            image.set_alpha(style.opacity)
            self._image = image
            self._image_source = source
        return self._image

    def rect(self, surface: pygame.Surface) -> pygame.Rect:
        """Where the label is drawn on `surface` (its bottom-right corner,
        inside the margin)."""
        image = self._render()
        margin = self._margin()
        return image.get_rect(
            bottomright=(surface.get_width() - margin, surface.get_height() - margin)
        )

    def draw(self, surface: pygame.Surface) -> None:
        """Draws the label on `surface` (the logical screen); nothing when off."""
        if not self.enabled:
            return
        surface.blit(
            self._render(),
            self.rect(surface),
            special_flags=alpha_blit_flag(sys.platform),
        )
