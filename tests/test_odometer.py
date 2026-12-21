"""The odometer (ui_widgets/odometer.py): which digits roll, in which direction, retargeting while
rolling, digits that appear or leave, and clipping. The clock is passed in, so no test waits."""

from __future__ import annotations

from types import SimpleNamespace

import pygame
import pytest

from pygamine.ui_widgets.odometer import Odometer

DURATION = 200


@pytest.fixture
def widget():
    font = pygame.font.Font(None, 32)
    height = font.get_height()
    return SimpleNamespace(
        font=font, color=(255, 255, 255), rect=pygame.Rect(0, 20, 300, height)
    )


@pytest.fixture
def odometer(widget) -> Odometer:
    odometer = Odometer(DURATION)
    odometer.bind(
        widget.rect, widget.font, widget.color, pygame.Rect(0, 0, 400, 100), 0
    )
    return odometer


def rolling_chars(odometer: Odometer) -> list[tuple[str, str]]:
    """(from, to) of every slot that rolls, rightmost first."""
    return [(s.from_char, s.to_char) for s in odometer._slots if s.rolls]


def test_only_the_digits_that_change_roll(odometer):
    odometer.snap("12,345$")

    odometer.set_target("12,346$", 1, now_ms=0)

    assert rolling_chars(odometer) == [("5", "6")]
    assert odometer.text == "12,346$"


def test_a_carry_rolls_every_digit_it_changes_but_not_the_separator_or_sign(odometer):
    odometer.snap("12,999$")

    odometer.set_target("13,000$", 1, now_ms=0)

    assert rolling_chars(odometer) == [("9", "0"), ("9", "0"), ("9", "0"), ("2", "3")]


def test_the_same_text_rolls_nothing(odometer):
    odometer.snap("500$")

    odometer.set_target("500$", -1, now_ms=0)

    assert rolling_chars(odometer) == []
    assert not odometer.is_rolling(0)


def test_everything_stops_after_the_duration(odometer):
    odometer.snap("100$")
    odometer.set_target("101$", 1, now_ms=1000)

    assert odometer.is_rolling(1000 + DURATION - 1)
    assert not odometer.is_rolling(1000 + DURATION)


def blits(odometer: Odometer, monkeypatch, now_ms: int) -> list[tuple[str, int]]:
    """(character, vertical offset from its cell) of everything drawn at `now_ms`."""
    drawn = []
    monkeypatch.setattr(
        odometer,
        "_blit",
        lambda surface, char, cell, dy: drawn.append((char, dy)),
    )
    odometer.draw(pygame.Surface((400, 100)), now_ms)
    return drawn


def test_money_up_the_old_digit_leaves_at_the_top_and_the_new_one_comes_from_below(
    odometer, monkeypatch
):
    odometer.snap("0$")
    odometer.set_target("1$", 1, now_ms=0)

    drawn = dict(blits(odometer, monkeypatch, DURATION // 2))

    assert drawn["0"] < 0 < drawn["1"]


def test_money_down_the_new_digit_comes_from_the_top(odometer, monkeypatch):
    odometer.snap("1$")
    odometer.set_target("0$", -1, now_ms=0)

    drawn = dict(blits(odometer, monkeypatch, DURATION // 2))

    assert drawn["1"] > 0 > drawn["0"]


def test_a_roll_starts_a_cell_away_and_ends_in_place(odometer, monkeypatch, widget):
    odometer.snap("0$")
    odometer.set_target("1$", 1, now_ms=0)

    assert dict(blits(odometer, monkeypatch, 0)) == {
        "0": 0,
        "1": widget.rect.height,
        "$": 0,
    }
    assert blits(odometer, monkeypatch, DURATION) == [("$", 0), ("1", 0)]


def test_a_change_during_a_roll_retargets_to_the_newest_text(odometer):
    odometer.snap("100$")
    odometer.set_target("101$", 1, now_ms=0)
    odometer.set_target("102$", 1, now_ms=DURATION // 2)

    assert odometer.text == "102$"
    assert rolling_chars(odometer) == [("1", "2")]
    # The retarget restarts the roll of the digit that changed again.
    assert odometer.is_rolling(DURATION // 2 + DURATION - 1)
    assert not odometer.is_rolling(DURATION // 2 + DURATION)


def test_a_digit_already_rolling_toward_the_right_character_keeps_its_clock(odometer):
    odometer.snap("109$")
    odometer.set_target("110$", 1, now_ms=0)  # the 9 -> 0 and 0 -> 1 roll
    started = {s.to_char: s.started_ms for s in odometer._slots if s.direction}

    odometer.set_target("110$", -1, now_ms=100)  # same target again: nothing restarts

    assert {s.to_char: s.started_ms for s in odometer._slots if s.direction} == started


def test_changes_are_never_queued(odometer):
    odometer.snap("0$")
    for i, now in enumerate(range(0, 100, 10), start=1):
        odometer.set_target(f"{i % 10}$", 1, now_ms=now)

    # One roll in flight for that digit, ending DURATION after the last change.
    assert odometer.text == "0$"
    assert odometer.is_rolling(90 + DURATION - 1)
    assert not odometer.is_rolling(90 + DURATION)


def test_a_new_leading_digit_rolls_in_at_the_left(odometer):
    odometer.snap("999$")

    odometer.set_target("1,000$", 1, now_ms=0)

    assert odometer.text == "1,000$"
    assert rolling_chars(odometer) == [("9", "0"), ("9", "0"), ("9", "0"), ("", "1")]
    # The separator that appeared doesn't roll.
    assert [s.rolls for s in odometer._slots if s.to_char == ","] == [False]


def test_a_leaving_digit_rolls_out_at_the_left_and_is_then_gone(odometer):
    odometer.snap("1,000$")

    odometer.set_target("999$", -1, now_ms=0)

    assert odometer.text == "999$"
    assert ("1", "") in rolling_chars(odometer)
    surface = pygame.Surface((400, 100), pygame.SRCALPHA)
    odometer.draw(surface, DURATION)
    assert all(s.to_char for s in odometer._slots)  # the leaving digit was dropped


def test_digits_are_clipped_to_the_plate(odometer, widget):
    odometer.bind(
        widget.rect,
        widget.font,
        widget.color,
        pygame.Rect(0, widget.rect.top + 10, 400, 12),
        0,
    )
    odometer.snap("0$")
    odometer.set_target("1$", 1, now_ms=0)
    surface = pygame.Surface((400, 100), pygame.SRCALPHA)

    odometer.draw(surface, DURATION // 3)

    rows = [y for y in range(100) if any(surface.get_at((x, y)).a for x in range(400))]
    assert rows
    assert min(rows) >= widget.rect.top + 10
    assert max(rows) < widget.rect.top + 10 + 12


def test_drawing_leaves_the_surfaces_clip_as_it_was(odometer):
    odometer.snap("5$")
    surface = pygame.Surface((400, 100))
    surface.set_clip(pygame.Rect(3, 4, 50, 60))

    odometer.draw(surface, 0)

    assert surface.get_clip() == pygame.Rect(3, 4, 50, 60)


def test_a_resting_odometer_looks_like_the_text(odometer, widget):
    odometer.snap("12,345$")
    surface = pygame.Surface((400, 100), pygame.SRCALPHA)

    odometer.draw(surface, 0)

    ink = pygame.mask.from_surface(surface).get_bounding_rects()
    assert ink
    assert max(r.right for r in ink) <= widget.rect.right


def drawn_cells(
    odometer: Odometer, monkeypatch, now_ms: int
) -> list[tuple[str, pygame.Rect]]:
    """(character, cell) of every glyph drawn at `now_ms`, empty ones left out."""
    drawn = []

    def record(surface, char, cell, dy):
        if char:
            drawn.append((char, cell.copy()))

    monkeypatch.setattr(odometer, "_blit", record)
    odometer.draw(pygame.Surface((400, 100)), now_ms)
    return drawn


def test_a_leaving_separator_stays_until_its_digits_have_rolled_out(
    odometer, monkeypatch
):
    odometer.snap("1,000$")

    odometer.set_target("999$", -1, now_ms=0)

    mid = [c for c, _ in drawn_cells(odometer, monkeypatch, DURATION // 2)]
    # The leaving "1" still sits behind its comma, never glued to the digits ("1999$").
    assert mid.index(",") < mid.index("1")
    assert [c for c, _ in drawn_cells(odometer, monkeypatch, DURATION)] == list("$999")


def test_a_digit_that_was_leaving_rolls_back_in_on_a_reversal(odometer, monkeypatch):
    odometer.snap("1,000$")
    odometer.set_target("999$", -1, now_ms=0)

    odometer.set_target("1,000$", 1, now_ms=DURATION // 2)

    assert odometer.text == "1,000$"
    assert ("", "1") in rolling_chars(odometer)
    mid = [
        c for c, _ in drawn_cells(odometer, monkeypatch, DURATION // 2 + DURATION // 4)
    ]
    assert "1" in mid and "," in mid
    assert [c for c, _ in drawn_cells(odometer, monkeypatch, 10 * DURATION)] == list(
        "$000,1"
    )


def test_a_different_character_after_a_leaving_one_starts_from_its_glyph(odometer):
    odometer.snap("10$")
    odometer.set_target("9$", -1, now_ms=0)  # the "1" is leaving

    odometer.set_target("19$", 1, now_ms=10)  # a "1" comes back, the 9 stays

    assert odometer.text == "19$"
    assert ("", "1") in rolling_chars(odometer)


def leftmost_x(odometer: Odometer, monkeypatch, now_ms: int) -> int:
    return drawn_cells(odometer, monkeypatch, now_ms)[-1][1].x


def test_the_neighbors_of_a_rolling_digit_do_not_jump(odometer, monkeypatch):
    # The digits of most fonts are all the same width, so give "1" a narrower glyph, as a
    # proportional font would.
    widths = {"0": 20, "1": 12, "$": 20, "": 0}
    monkeypatch.setattr(odometer, "_natural_width", lambda char: widths[char])
    odometer.snap("10$")
    before = leftmost_x(odometer, monkeypatch, 0)
    odometer.snap("11$")
    after = leftmost_x(odometer, monkeypatch, 0)
    assert before != after  # the widths differ, so this test means something
    odometer.snap("10$")
    odometer.set_target("11$", 1, now_ms=0)

    # The leading "1" doesn't move when the roll starts, nor at its end, and moves smoothly.
    assert leftmost_x(odometer, monkeypatch, 0) == before
    middle = leftmost_x(odometer, monkeypatch, DURATION // 2)
    assert min(before, after) <= middle <= max(before, after)
    assert leftmost_x(odometer, monkeypatch, DURATION) == after


def test_a_text_too_wide_for_the_room_is_scaled_to_fit(odometer, widget):
    odometer.bind(
        widget.rect, widget.font, widget.color, pygame.Rect(0, 0, 400, 100), 200
    )
    odometer.snap("100,000,000$")
    surface = pygame.Surface((400, 100), pygame.SRCALPHA)

    odometer.draw(surface, 0)

    ink = pygame.mask.from_surface(surface).get_bounding_rects()
    assert min(r.left for r in ink) >= 200
    assert max(r.right for r in ink) <= widget.rect.right


def test_a_short_text_is_not_scaled(odometer):
    odometer.snap("5$")

    odometer.draw(pygame.Surface((400, 100)), 0)

    assert odometer._fit == 1.0


def test_a_draw_offset_moves_every_cell_with_the_sliding_hud(odometer, monkeypatch):
    odometer.snap("1234")
    still = list(drawn_cells(odometer, monkeypatch, 0))

    moved: list[tuple[str, pygame.Rect]] = []
    monkeypatch.setattr(
        odometer, "_blit", lambda surface, char, cell, dy: moved.append((char, cell))
    )
    odometer.draw(pygame.Surface((400, 100)), 0, (-30, 7))

    assert [(c, r.move(30, -7)) for c, r in moved] == still


def test_set_color_redraws_the_glyphs_only_when_it_changes(odometer):
    odometer.snap("12")
    odometer.draw(pygame.Surface((400, 100)), 0)
    cached = dict(odometer._glyphs)

    odometer.set_color((255, 255, 255))
    assert odometer._glyphs == cached

    odometer.set_color((255, 0, 0))
    assert not odometer._glyphs


def test_binding_again_keeps_the_glyphs_of_the_same_font(odometer, widget):
    odometer.snap("12")
    odometer.draw(pygame.Surface((400, 100)), 0)
    cached = dict(odometer._glyphs)

    odometer.bind(
        widget.rect.move(5, 0),
        widget.font,
        widget.color,
        pygame.Rect(0, 0, 400, 100),
        0,
    )

    assert odometer._glyphs == cached


def test_binding_a_new_font_drops_the_cached_glyphs(odometer, widget):
    odometer.snap("12")
    odometer.draw(pygame.Surface((400, 100)), 0)
    assert odometer._glyphs

    odometer.bind(
        widget.rect,
        pygame.font.Font(None, 40),
        widget.color,
        pygame.Rect(0, 0, 400, 100),
        0,
    )

    assert not odometer._glyphs


def test_a_draw_offset_moves_the_plate_clip_too(odometer, widget):
    odometer.bind(
        widget.rect,
        widget.font,
        widget.color,
        pygame.Rect(0, widget.rect.top + 10, 400, 12),
        0,
    )
    odometer.snap("0$")
    odometer.set_target("1$", 1, now_ms=0)
    surface = pygame.Surface((400, 100), pygame.SRCALPHA)

    odometer.draw(surface, DURATION // 3, (0, 15))

    rows = [y for y in range(100) if any(surface.get_at((x, y)).a for x in range(400))]
    assert rows
    assert min(rows) >= widget.rect.top + 10 + 15
    assert max(rows) < widget.rect.top + 10 + 15 + 12


def test_the_glyphs_are_blitted_with_the_alpha_blit_flag(odometer, monkeypatch):
    from pygamine.util.blend import ALPHA_BLIT

    odometer.snap("1")
    flags = []

    class Spy(pygame.Surface):
        def blit(self, source, dest, area=None, special_flags=0):
            flags.append(special_flags)
            return super().blit(source, dest, area, special_flags)

    odometer.draw(Spy((400, 100), pygame.SRCALPHA), 0)

    assert flags == [ALPHA_BLIT]


def test_a_roll_needs_some_time():
    with pytest.raises(AssertionError):
        Odometer(0)


def test_a_roll_goes_up_or_down(odometer):
    odometer.snap("1")
    with pytest.raises(AssertionError):
        odometer.set_target("2", 0, now_ms=0)


def test_drawing_before_binding_is_an_error():
    with pytest.raises(AssertionError):
        Odometer(DURATION).draw(pygame.Surface((10, 10)), 0)


def test_the_odometer_is_part_of_the_public_api():
    import pygamine

    assert pygamine.Odometer is Odometer


@pytest.mark.parametrize("digits", range(9, 41, 3))
def test_a_scaled_text_ends_exactly_at_the_left_limit(
    odometer, widget, monkeypatch, digits
):
    # Rounding every cell's width separately would add up to half a pixel per character and
    # push the leading digit left of the limit.
    odometer.bind(
        widget.rect, widget.font, widget.color, pygame.Rect(0, 0, 400, 100), 200
    )
    odometer.snap("7" * digits)

    cells = drawn_cells(odometer, monkeypatch, 0)

    assert len(cells) == digits
    assert cells[0][1].right == widget.rect.right
    assert cells[-1][1].left == 200
    for (_, cell), (_, next_cell) in zip(cells, cells[1:]):
        assert next_cell.right == cell.left  # no gaps and no overlaps


def test_the_glyph_cache_stays_bounded_while_the_fit_changes(odometer, widget):
    odometer.bind(
        widget.rect, widget.font, widget.color, pygame.Rect(0, 0, 400, 100), 200
    )
    surface = pygame.Surface((400, 100), pygame.SRCALPHA)
    sizes = set()

    for digits in range(9, 60):
        odometer.snap("7" * digits)
        odometer.draw(surface, 0)
        sizes.add(round(odometer._fit * 1000))
        assert len(odometer._glyphs) <= 1  # only "7" at the current fit

    assert len(sizes) > 10  # the fit really did change many times
