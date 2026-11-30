"""Word wrapping for a pygame font: `wrap_text()`.

One helper for every game that lays out text in a fixed-width box (menus,
tooltips, credits, the notice pill).
"""

from __future__ import annotations

import pygame


def _break_word(font: pygame.font.Font, word: str, width: int) -> list[str]:
    """`word` cut by characters into pieces no wider than `width` (a single
    character wider than `width` stays whole)."""
    pieces: list[str] = []
    while font.size(word)[0] > width and len(word) > 1:
        # The largest cut that fits (at least 1), by binary search.
        low, high = 1, len(word) - 1
        while low < high:
            mid = (low + high + 1) // 2
            if font.size(word[:mid])[0] > width:
                high = mid - 1
            else:
                low = mid
        cut = low
        pieces.append(word[:cut])
        word = word[cut:]
    return pieces + [word]


def _wrap_paragraph(
    font: pygame.font.Font, text: str, width: int, break_words: bool
) -> list[str]:
    lines: list[str] = []
    line = ""
    for word in text.split():
        if break_words:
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
    if line:
        lines.append(line)
    return lines


def wrap_text(
    font: pygame.font.Font,
    text: str,
    width: int,
    max_lines: int | None = None,
    *,
    break_words: bool = False,
) -> list[str]:
    """Word wrap of `text` into lines no wider than `width` (measured with `font`).

    Words are split at whitespace; an explicit newline starts a new line (blank
    lines in the middle stay, blank lines at the end are dropped). A word wider
    than `width` gets a line of its own and stays whole (it is wider than
    `width`), unless `break_words` is true: then it is cut by characters. No
    line is ever empty because of a long first word. Empty text gives `[]`.

    With `max_lines`, what doesn't fit is cut off and the last line ends with
    an ellipsis (it still fits `width`); without it every line is returned.
    `max_lines` must be at least 1."""
    if max_lines is not None and max_lines < 1:
        raise ValueError(f"max_lines must be at least 1, not {max_lines}")
    lines: list[str] = []
    for paragraph in text.splitlines():
        lines.extend(_wrap_paragraph(font, paragraph, width, break_words) or [""])
    while lines and not lines[-1]:
        lines.pop()
    if max_lines is not None and len(lines) > max_lines:
        lines = lines[:max_lines]
        while len(lines) > 1 and not lines[-1]:
            lines.pop()  # no lone ellipsis after a blank line
        last = lines[-1].rstrip() + "…"
        while len(last) > 1 and font.size(last)[0] > width:
            last = last[:-2].rstrip() + "…"
        lines[-1] = last
    return lines
