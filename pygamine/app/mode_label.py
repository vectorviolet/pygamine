"""The small label that names the new window mode after F11.

A dark rounded pill with white text near the bottom center of the logical
screen. It shows for `hold_ms`, then fades out over `fade_ms`; showing it
again restarts it with the new text. It runs on real time
(`pygame.time.get_ticks()`), so it keeps going while a game is paused.

The text comes from localization (`window_mode.<mode>`, e.g.
`window_mode.fullscreen`) and falls back to English ("Fullscreen",
"Windowed", "Borderless") when the game's language files lack the key.
`Application` owns one (`Application.mode_label`); turn it off with
`mode_label.enabled = False` or restyle it by replacing `mode_label.style`.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

import pygame

from pygamine.util.blend import alpha_blit_flag
from pygamine.util.localization import localization

_KEY_PREFIX = "window_mode."


@dataclass
class ModeLabelStyle:
    """How the label looks and how long it stays. Every field can be changed."""

    font: pygame.font.Font | None = None  # None: pygame's default font
    font_size: int = 24  # used only when `font` is None
    text_color: tuple[int, int, int] = (255, 255, 255)
    background: tuple[int, int, int, int] = (0, 0, 0, 170)
    padding: tuple[int, int] = (20, 10)  # horizontal, vertical
    corner_radius: int = 12
    bottom_margin: int = 40  # from the pill's bottom to the screen's bottom
    hold_ms: int = 1500
    fade_ms: int = 300


def mode_text(mode: str) -> str:
    """The label text for a window mode: localized `window_mode.<mode>`,
    else the English fallback ("Fullscreen")."""
    try:
        return localization.tr(_KEY_PREFIX + mode)
    except KeyError:
        return mode.capitalize()


class ModeLabel:
    """Shows the name of the current window mode for a moment."""

    def __init__(self, style: ModeLabelStyle | None = None) -> None:
        self.enabled = True
        self.style = style if style is not None else ModeLabelStyle()
        self._text = ""
        self._shown_at = 0
        self._active = False

    @property
    def text(self) -> str:
        """The text of the last `show()` (what is on screen while visible)."""
        return self._text

    def show(self, mode: str) -> None:
        """Starts (or restarts) the label for `mode`. Does nothing when disabled."""
        if not self.enabled:
            return
        self._text = mode_text(mode)
        self._shown_at = pygame.time.get_ticks()
        self._active = True

    def opacity(self) -> int:
        """0-255 right now: 255 while held, fading to 0, then 0 once expired."""
        if not self._active:
            return 0
        style = self.style
        elapsed = pygame.time.get_ticks() - self._shown_at
        if elapsed < style.hold_ms:
            return 255
        if style.fade_ms <= 0 or elapsed >= style.hold_ms + style.fade_ms:
            self._active = False
            return 0
        return round(255 * (1 - (elapsed - style.hold_ms) / style.fade_ms))

    def draw(self, surface: pygame.Surface) -> None:
        """Draws the label on `surface` (the logical screen), if it is visible."""
        alpha = self.opacity()
        if alpha == 0:
            return
        style = self.style
        font = style.font or pygame.font.Font(None, style.font_size)
        text = font.render(self._text, True, style.text_color)
        pad_x, pad_y = style.padding
        pill = pygame.Surface(
            (text.get_width() + 2 * pad_x, text.get_height() + 2 * pad_y),
            pygame.SRCALPHA,
        )
        pygame.draw.rect(
            pill, style.background, pill.get_rect(), border_radius=style.corner_radius
        )
        pill.blit(text, (pad_x, pad_y))
        pill.set_alpha(alpha)
        rect = pill.get_rect(
            midbottom=(
                surface.get_width() // 2,
                surface.get_height() - style.bottom_margin,
            )
        )
        surface.blit(pill, rect, special_flags=alpha_blit_flag(sys.platform))
