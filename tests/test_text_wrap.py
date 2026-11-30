"""wrap_text: the word wrap shared by the notice pill and the games."""

from __future__ import annotations

import pygame
import pytest

from pygamine.util.text_wrap import wrap_text


@pytest.fixture
def font() -> pygame.font.Font:
    return pygame.font.Font(None, 24)


def test_text_wraps_at_spaces_within_the_width(font):
    text = "aaa bbb ccc ddd eee"
    width = font.size("aaa bbb")[0]
    lines = wrap_text(font, text, width)
    assert lines == ["aaa bbb", "ccc ddd", "eee"]
    assert " ".join(lines) == text


def test_text_that_fits_is_one_line(font):
    assert wrap_text(font, "Short", 380) == ["Short"]


def test_empty_text_gives_no_lines(font):
    assert wrap_text(font, "", 100) == []
    assert wrap_text(font, "   ", 100) == []


def test_a_first_word_wider_than_the_width_gets_a_line_of_its_own(font):
    width = font.size("short")[0]
    lines = wrap_text(font, "extraordinarily short", width)
    assert lines == ["extraordinarily", "short"]  # no empty first line
    assert font.size("extraordinarily")[0] > width


def test_a_long_word_in_the_middle_stays_whole_on_its_own_line(font):
    width = font.size("aa bb")[0]
    assert wrap_text(font, "aa bb WWWWWWWWWWWWWW cc", width) == [
        "aa bb",
        "WWWWWWWWWWWWWW",
        "cc",
    ]


def test_break_words_cuts_a_long_word_by_characters(font):
    lines = wrap_text(font, "W" * 80, 150, break_words=True)
    assert len(lines) > 1 and all(font.size(line)[0] <= 150 for line in lines)
    assert "".join(lines) == "W" * 80


def test_break_words_keeps_the_text_before_a_long_word(font):
    lines = wrap_text(font, "hi " + "W" * 80, 150, break_words=True)
    assert lines[0] == "hi" and "".join(lines[1:]) == "W" * 80


def test_explicit_newlines_start_a_new_line(font):
    assert wrap_text(font, "One\nTwo", 500) == ["One", "Two"]
    assert wrap_text(font, "One\n\nTwo", 500) == ["One", "", "Two"]
    assert wrap_text(font, "One\n\n", 500) == ["One"]


def test_max_lines_cuts_with_an_ellipsis_that_still_fits(font):
    lines = wrap_text(font, "word " * 60, 200, 2)
    assert len(lines) == 2
    assert lines[1].endswith("…") and font.size(lines[1])[0] <= 200
    assert " …" not in lines[1]


def test_max_lines_counts_explicit_newlines(font):
    three = wrap_text(font, "One\nTwo\nThree", 500, 2)
    assert three == ["One", "Two…"]


def test_text_within_max_lines_is_unchanged(font):
    assert wrap_text(font, "One\nTwo", 500, 2) == ["One", "Two"]


def test_without_max_lines_every_line_is_returned(font):
    assert len(wrap_text(font, "word " * 60, 200)) > 2


def test_max_lines_below_one_is_refused(font):
    with pytest.raises(ValueError):
        wrap_text(font, "text", 100, 0)


def test_the_ellipsis_never_stands_alone_after_a_blank_line(font):
    assert wrap_text(font, "Title\n\nBody text", 500, 2) == ["Title…"]


def test_a_very_long_word_is_cut_into_pieces_that_fit_and_rejoin(font):
    word = "Wi" * 400
    lines = wrap_text(font, word, 150, break_words=True)
    assert all(font.size(line)[0] <= 150 for line in lines)
    assert "".join(lines) == word
    # Each piece is as long as it can be: adding the next character overflows.
    rest = word
    for line in lines[:-1]:
        rest = rest[len(line) :]
        assert font.size(line + rest[0])[0] > 150
