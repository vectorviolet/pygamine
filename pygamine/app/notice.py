"""The shared bottom-center slot, and the notices that use it.

One dark rounded pill near the bottom center of the logical screen. The F11
window-mode label (`ModeLabel`) and notices (`Notice`) both show in it, and the
newest wins: showing either replaces whatever is on screen at once, so only the
current message is ever visible. Not top center: a browser's own fullscreen
notification sits there.

A message holds for its `hold_ms`, then fades out over `fade_ms`. It runs on
real time (`pygame.time.get_ticks()`), so it keeps going while a game is
paused. Long text wraps to at most `PillStyle.max_lines` lines. The pill is
rendered once per show, when it is first drawn at the real screen width (again
only if the style or that width changes).

`Application` owns the slot (`Application.notice_slot`), the label
(`Application.mode_label`) and the notices (`Application.notice`). Restyle the
look for both by assigning a new `PillStyle` to `notice_slot.style`.

Notice text comes from localization (the `key`) with the English `fallback`
when the game has no such key. On the web the engine shows
`notice.private_window` once per page load (see `Application`); the engine's
own keys are listed in `Notice.TEXT_KEYS`.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

import pygame

from pygamine.util.blend import alpha_blit_flag
from pygamine.util.localization import localization

PRIVATE_WINDOW_KEY = "notice.private_window"
PRIVATE_WINDOW_TEXT = (
    "Progress is saved in this browser. Private windows don't keep it."
)

DEFAULT_HOLD_MS = 6000
DEFAULT_FADE_MS = 500
_SCREEN_MARGIN = 8  # the pill never gets closer than this to the screen's sides


@dataclass(frozen=True)
class PillStyle:
    """How the pill looks. Immutable: restyle by assigning a new one
    (`dataclasses.replace(slot.style, ...)`)."""

    font: pygame.font.Font | None = None  # None: pygame's default font
    font_size: int = 24  # used only when `font` is None
    text_color: tuple[int, int, int] = (255, 255, 255)
    background: tuple[int, int, int, int] = (0, 0, 0, 170)
    padding: tuple[int, int] = (20, 10)  # horizontal, vertical
    corner_radius: int = 12
    bottom_margin: int = 40  # from the pill's bottom to the screen's bottom
    max_width: int = 800  # the pill's widest size (also limited by the screen)
    max_lines: int = 2  # longer text is cut with an ellipsis
    antialias: bool = True  # False: hard-edged, pixel-crisp text (for pixel art)


def _break_word(font: pygame.font.Font, word: str, width: int) -> list[str]:
    """`word` cut by characters into pieces no wider than `width` (a single
    character wider than `width` stays whole)."""
    pieces: list[str] = []
    while font.size(word)[0] > width and len(word) > 1:
        cut = len(word) - 1
        while cut > 1 and font.size(word[:cut])[0] > width:
            cut -= 1
        pieces.append(word[:cut])
        word = word[cut:]
    return pieces + [word]


def _wrap_paragraph(font: pygame.font.Font, text: str, width: int) -> list[str]:
    lines: list[str] = []
    line = ""
    for word in text.split():
        *full, word = _break_word(font, word, width)
        if full:
            if line:
                lines.append(line)
            lines.extend(full)
            line = ""
        candidate = f"{line} {word}" if line else word
        if line and font.size(candidate)[0] > width:
            lines.append(line)
            line = word
        else:
            line = candidate
    return [*lines, line]


def wrap_text(
    font: pygame.font.Font, text: str, width: int, max_lines: int
) -> list[str]:
    """Word wrap of `text` into at most `max_lines` lines no wider than `width`.
    An explicit newline starts a new line; a word wider than `width` is broken
    by characters; what doesn't fit in `max_lines` is cut off with an ellipsis."""
    lines: list[str] = []
    for paragraph in text.splitlines() or [""]:
        lines.extend(_wrap_paragraph(font, paragraph, width))
    while len(lines) > 1 and not lines[-1]:
        lines.pop()
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1].rstrip() + "…"
        while len(last) > 1 and font.size(last)[0] > width:
            last = last[:-2].rstrip() + "…"
        lines[-1] = last
    return lines


class BottomSlot:
    """The one bottom-center slot. Show text with `show()`; draw it last."""

    def __init__(self, style: PillStyle | None = None) -> None:
        self.style: PillStyle = style if style is not None else PillStyle()
        self._text = ""
        self._owner: object | None = None
        self._shown_at = 0
        self._hold_ms = 0
        self._fade_ms = 0
        self._active = False
        # The rendered pill and what it was built from.
        self._pill: pygame.Surface | None = None
        # What the pill was built from; it is built in draw(), at the real
        # screen width, once per show() (again if the style or the width changes).
        self._pill_source: tuple[str, PillStyle, int] | None = None

    @property
    def text(self) -> str:
        """The text of the last `show()` (what is on screen while visible)."""
        return self._text

    @property
    def owner(self) -> object | None:
        """Who showed the current message (None before the first)."""
        return self._owner

    def show(self, text: str, owner: object, hold_ms: int, fade_ms: int) -> None:
        """Replaces whatever is showing with `text`, starting its timer."""
        self._text = text
        self._owner = owner
        self._hold_ms = hold_ms
        self._fade_ms = fade_ms
        self._shown_at = pygame.time.get_ticks()
        self._active = True
        self._pill = None
        self._pill_source = None

    def opacity(self) -> int:
        """0-255 right now: 255 while held, fading to 0, then 0 once expired."""
        if not self._active:
            return 0
        elapsed = pygame.time.get_ticks() - self._shown_at
        if elapsed < self._hold_ms:
            return 255
        if self._fade_ms <= 0 or elapsed >= self._hold_ms + self._fade_ms:
            self._active = False
            return 0
        return round(255 * (1 - (elapsed - self._hold_ms) / self._fade_ms))

    def _build(self, limit: int) -> pygame.Surface:
        style = self.style
        font = style.font or pygame.font.Font(None, style.font_size)
        pad_x, pad_y = style.padding
        lines = wrap_text(font, self._text, limit - 2 * pad_x, style.max_lines)
        rendered = [
            font.render(line, style.antialias, style.text_color) for line in lines
        ]
        inner_w = max(image.get_width() for image in rendered)
        line_h = font.get_linesize()
        pill = pygame.Surface(
            (inner_w + 2 * pad_x, line_h * len(rendered) + 2 * pad_y), pygame.SRCALPHA
        )
        pygame.draw.rect(
            pill, style.background, pill.get_rect(), border_radius=style.corner_radius
        )
        for i, image in enumerate(rendered):
            x = (pill.get_width() - image.get_width()) // 2
            pill.blit(image, (x, pad_y + i * line_h))
        self._pill = pill
        self._pill_source = (self._text, style, limit)
        return pill

    def draw(self, surface: pygame.Surface) -> None:
        """Draws the pill on `surface` (the logical screen), if it is visible."""
        alpha = self.opacity()
        if alpha == 0:
            return
        limit = min(self.style.max_width, surface.get_width() - 2 * _SCREEN_MARGIN)
        if self._pill is None or self._pill_source != (self._text, self.style, limit):
            self._build(limit)
        assert self._pill is not None
        self._pill.set_alpha(alpha)
        rect = self._pill.get_rect(
            midbottom=(
                surface.get_width() // 2,
                surface.get_height() - self.style.bottom_margin,
            )
        )
        surface.blit(self._pill, rect, special_flags=alpha_blit_flag(sys.platform))


class Notice:
    """Short localized messages in the shared slot: `show(key, fallback)`."""

    # Every localization key the engine itself shows, so a game can whitelist
    # them in a "no unused key" test or check its language files for them.
    TEXT_KEYS: tuple[str, ...] = (PRIVATE_WINDOW_KEY,)

    def __init__(self, slot: BottomSlot | None = None) -> None:
        self.slot = slot if slot is not None else BottomSlot()
        self.enabled = True
        self.fade_ms = DEFAULT_FADE_MS
        self._text = ""

    @property
    def text(self) -> str:
        """The text of the last notice shown (empty before the first)."""
        return self._text

    def show(self, key: str, fallback: str, *, hold_ms: int = DEFAULT_HOLD_MS) -> None:
        """Shows the text of localization `key`, or `fallback` (English) when
        the game has none, replacing whatever the slot shows. Wraps to at most
        two lines. Does nothing when disabled."""
        if not self.enabled:
            return
        try:
            text = localization.tr(key)
        except KeyError:
            text = fallback
        self._text = text
        self.slot.show(text, self, hold_ms, self.fade_ms)

    def opacity(self) -> int:
        """0-255 for the notice on screen; 0 when the slot shows something else."""
        return self.slot.opacity() if self.slot.owner is self else 0
