"""The shared British-to-American word list games hand to codespell (ADR 0010)."""

from __future__ import annotations

import re
from pathlib import Path

LIST = Path(__file__).resolve().parent.parent / "pygamine" / "devtools"
LIST = LIST / "codespell-en-us.txt"


def test_every_line_is_a_lowercase_word_pair() -> None:
    lines = LIST.read_text(encoding="utf-8").splitlines()
    assert lines
    bad = [line for line in lines if not re.fullmatch(r"[a-z]+->[a-z]+", line)]
    assert bad == []


def test_lines_are_sorted_and_unique() -> None:
    lines = LIST.read_text(encoding="utf-8").splitlines()
    assert lines == sorted(set(lines))


def test_no_word_is_both_flagged_and_a_replacement() -> None:
    pairs = [line.split("->") for line in LIST.read_text(encoding="utf-8").splitlines()]
    flagged = {wrong for wrong, _ in pairs}
    assert flagged.isdisjoint(right for _, right in pairs)
