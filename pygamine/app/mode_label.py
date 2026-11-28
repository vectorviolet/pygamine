"""The small label that names the new window mode after F11.

A dark rounded pill with white text near the bottom center of the logical
screen (the shared `BottomSlot`). It shows for `hold_ms`, then fades out over `fade_ms`; showing it
again restarts it with the new text. It runs on real time
(`pygame.time.get_ticks()`), so it keeps going while a game is paused.

The text comes from localization (`window_mode.<mode>`, e.g.
`window_mode.fullscreen`; the full list is `ModeLabel.TEXT_KEYS`) and falls back to English ("Fullscreen",
"Windowed", "Borderless") when the game's language files lack the key.
`Application` owns one (`Application.mode_label`); turn it off with
`mode_label.enabled = False` or restyle it by replacing `mode_label.style`.
It shares the bottom-center slot with notices (see `pygamine.app.notice`).
"""

from __future__ import annotations

from dataclasses import dataclass

import pygame

from pygamine.app.display import WINDOW_MODES
from pygamine.app.notice import BottomSlot, PillStyle
from pygamine.util.localization import localization

_KEY_PREFIX = "window_mode."


@dataclass(frozen=True)
class ModeLabelStyle(PillStyle):
    """The pill's look (`PillStyle`) plus how long the label stays. Immutable:
    restyle by assigning a new one (`dataclasses.replace(label.style, ...)`).
    Assigning it also restyles the shared pill, so notices look the same."""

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
    """Shows the name of the current window mode for a moment, in the shared
    bottom-center slot (a newer notice replaces it, and vice versa)."""

    # Every localization key the label reads, so a game can whitelist them in a
    # "no unused key" test or check its language files for them.
    TEXT_KEYS: tuple[str, ...] = tuple(_KEY_PREFIX + mode for mode in WINDOW_MODES)

    def __init__(
        self, style: ModeLabelStyle | None = None, slot: BottomSlot | None = None
    ) -> None:
        self.enabled = True
        self.slot = slot if slot is not None else BottomSlot()
        self._style = style if style is not None else ModeLabelStyle()
        self.slot.style = self._style
        self._text = ""

    @property
    def style(self) -> ModeLabelStyle:
        return self._style

    @style.setter
    def style(self, style: ModeLabelStyle) -> None:
        self._style = style
        self.slot.style = style

    @property
    def text(self) -> str:
        """The text of the last `show()`."""
        return self._text

    def show(self, mode: str) -> None:
        """Starts (or restarts) the label for `mode`. Does nothing when disabled."""
        if not self.enabled:
            return
        self._text = mode_text(mode)
        self.slot.show(self._text, self, self._style.hold_ms, self._style.fade_ms)

    def opacity(self) -> int:
        """0-255 right now; 0 once expired or when a notice replaced the label."""
        return self.slot.opacity() if self.slot.owner is self else 0

    def draw(self, surface: pygame.Surface) -> None:
        """Draws the slot (whatever it shows) on `surface`."""
        self.slot.draw(surface)
