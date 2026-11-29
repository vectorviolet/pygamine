"""The shared bottom-center notice: newest wins, wrapping, timing, web startup."""

from __future__ import annotations

import pygame
import pytest

from pygamine import web
from pygamine.app import notice as notice_module
from pygamine.app.mode_label import ModeLabel, ModeLabelStyle
from pygamine.app.notice import (
    PRIVATE_WINDOW_KEY,
    PRIVATE_WINDOW_TEXT,
    BottomSlot,
    Notice,
    PillStyle,
    wrap_text,
)
from pygamine.util.localization import Localization
from test_application import _TrackedApp

SIZE = (400, 300)
LONG = "Progress is saved in this browser. Private windows don't keep it."


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    now = {"ms": 1000}
    monkeypatch.setattr(pygame.time, "get_ticks", lambda: now["ms"])
    return now


@pytest.fixture(autouse=True)
def fresh_page(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every test is a new page load."""
    monkeypatch.setattr(web, "_private_window_notice_shown", False)


@pytest.fixture
def table(monkeypatch: pytest.MonkeyPatch, tmp_path) -> Localization:
    (tmp_path / "en.yaml").write_text("_meta: {name: English}\nx: y\n")
    (tmp_path / "tr.yaml").write_text(
        "_meta: {name: Turkce}\nx: y\nnotice: {private_window: GIZLI PENCERE}\n"
    )
    loc = Localization()
    loc.load(tmp_path)
    monkeypatch.setattr(notice_module, "localization", loc)
    return loc


def lit_pixels(surface: pygame.Surface) -> int:
    return sum(
        surface.get_at((x, y))[:3] != (0, 0, 0)
        for x in range(surface.get_width())
        for y in range(surface.get_height())
    )


def test_falls_back_to_the_english_text_without_a_key(table):
    notice = Notice()
    notice.show("some.missing", "English text")
    assert notice.text == "English text"


def test_uses_the_game_translation_when_it_has_the_key(table):
    table.set_language("tr")
    notice = Notice()
    notice.show(PRIVATE_WINDOW_KEY, PRIVATE_WINDOW_TEXT)
    assert notice.text == "GIZLI PENCERE"


def test_holds_six_seconds_then_fades_half_a_second(clock, table):
    notice = Notice()
    notice.show("k", "Hello")
    clock["ms"] += 5999
    assert notice.opacity() == 255
    clock["ms"] += 1 + 250  # halfway through the fade
    assert 120 <= notice.opacity() <= 135
    clock["ms"] += 250
    assert notice.opacity() == 0


def test_hold_ms_is_per_call(clock, table):
    notice = Notice()
    notice.show("k", "Hello", hold_ms=100)
    clock["ms"] += 99
    assert notice.opacity() == 255
    clock["ms"] += 1 + 500
    assert notice.opacity() == 0


def test_a_notice_replaces_the_f11_label_and_vice_versa(clock, table):
    slot = BottomSlot()
    label = ModeLabel(slot=slot)
    notice = Notice(slot)
    label.show("windowed")
    notice.show("k", "Careful")
    assert slot.text == "Careful"
    assert notice.opacity() == 255 and label.opacity() == 0
    label.show("fullscreen")
    assert slot.text == "Fullscreen"
    assert label.opacity() == 255 and notice.opacity() == 0
    notice.show("k", "Again")
    assert slot.text == "Again" and label.opacity() == 0


def test_a_newer_notice_restarts_the_timer(clock, table):
    notice = Notice()
    notice.show("k", "One")
    clock["ms"] += 6200  # mid fade
    assert 0 < notice.opacity() < 255
    notice.show("k", "Two")
    assert notice.text == "Two" and notice.opacity() == 255


def test_disabled_notice_shows_nothing(clock, table):
    notice = Notice()
    notice.enabled = False
    notice.show("k", "Hello")
    surface = pygame.Surface(SIZE)
    notice.slot.draw(surface)
    assert notice.opacity() == 0 and lit_pixels(surface) == 0


def test_long_text_wraps_to_two_lines_and_the_pill_is_taller(clock, table):
    font = pygame.font.Font(None, 24)
    one = wrap_text(font, "Short", 380, 2)
    assert one == ["Short"]
    lines = wrap_text(font, LONG, 380, 2)
    assert len(lines) == 2 and all(font.size(line)[0] <= 380 for line in lines)
    assert " ".join(lines) == LONG


def test_text_beyond_two_lines_is_cut_with_an_ellipsis():
    font = pygame.font.Font(None, 24)
    lines = wrap_text(font, "word " * 60, 200, 2)
    assert len(lines) == 2
    assert lines[1].endswith("…") and font.size(lines[1])[0] <= 200


def test_two_line_notice_is_drawn_bottom_center_inside_the_screen(clock, table):
    notice = Notice(BottomSlot(PillStyle(max_width=300)))  # forces two lines
    notice.show("k", LONG)
    surface = pygame.Surface(SIZE)
    notice.slot.draw(surface)
    xs = [
        x
        for x in range(SIZE[0])
        for y in range(SIZE[1])
        if surface.get_at((x, y))[:3] != (0, 0, 0)
    ]
    ys = [
        y
        for x in range(SIZE[0])
        for y in range(SIZE[1])
        if surface.get_at((x, y))[:3] != (0, 0, 0)
    ]
    assert min(xs) >= 8 and max(xs) <= SIZE[0] - 8
    assert abs((min(xs) + max(xs)) / 2 - SIZE[0] / 2) <= 1
    assert max(ys) <= SIZE[1] - 40
    assert max(ys) - min(ys) > 25  # the text spans two lines


def test_the_pill_is_built_once_per_show_not_per_frame(clock, table, monkeypatch):
    builds = []
    real_font = pygame.font.Font
    monkeypatch.setattr(
        pygame.font, "Font", lambda *a: builds.append(a) or real_font(*a)
    )
    notice = Notice()
    notice.show("k", LONG)
    surface = pygame.Surface((900, 300))  # wide enough: no re-wrap
    for _ in range(5):
        clock["ms"] += 100
        notice.slot.draw(surface)
    assert len(builds) == 1
    notice.show("k", "Other")
    assert len(builds) == 1  # lazy: built by the first draw after show()
    notice.slot.draw(surface)
    notice.slot.draw(surface)
    assert len(builds) == 2


def test_the_style_is_shared_and_replacing_it_rebuilds(clock, table):
    slot = BottomSlot()
    notice = Notice(slot)
    notice.show("k", "Hello")
    slot.style = PillStyle(bottom_margin=100, background=(255, 0, 0, 255))
    surface = pygame.Surface(SIZE)
    slot.draw(surface)
    assert surface.get_at((SIZE[0] // 2, SIZE[1] - 101))[0] > 0


def test_text_keys_list_the_engine_keys():
    assert Notice.TEXT_KEYS == ("notice.private_window",)


def test_web_startup_shows_the_private_window_notice_once(browser, clock, table):
    app = _TrackedApp()
    assert app.notice.text == ""  # not before the first frame
    app._frame()
    assert app.notice.text == PRIVATE_WINDOW_TEXT
    assert app.notice.opacity() == 255
    clock["ms"] += 7000
    app._frame()
    assert app.notice.opacity() == 0  # still not shown again
    second = _TrackedApp()  # a second Application in the same page load
    second._frame()
    assert second.notice.text == ""


def test_web_startup_notice_uses_the_game_translation(browser, clock, table):
    table.set_language("tr")
    app = _TrackedApp()
    app._frame()
    assert app.notice.text == "GIZLI PENCERE"


def test_the_startup_notice_can_be_turned_off(browser, clock, table):
    app = _TrackedApp(private_window_notice=False)
    app._frame()
    assert app.notice.text == "" and app.notice.opacity() == 0


def test_desktop_never_shows_the_startup_notice(clock, table):
    app = _TrackedApp()
    app._frame()
    assert app.notice.text == ""


def test_the_frame_draws_the_notice_while_paused_and_real_time_passes(clock, table):
    app = _TrackedApp()
    app.notice.show("k", "Hello")
    app.window.fill((0, 0, 0))
    app._frame()
    assert lit_pixels(app.window) > 0
    clock["ms"] += 7000
    app.window.fill((0, 0, 0))
    app._frame()
    assert lit_pixels(app.window) == 0


def test_a_screen_narrower_than_the_pill_wraps_it_tighter_once(
    clock, table, monkeypatch
):
    builds = []
    real_font = pygame.font.Font
    monkeypatch.setattr(
        pygame.font, "Font", lambda *a: builds.append(a) or real_font(*a)
    )
    notice = Notice()
    notice.show("k", LONG)
    narrow = pygame.Surface((220, 200))
    for _ in range(4):
        notice.slot.draw(narrow)
    assert len(builds) == 1  # one build at the real width, not per frame
    assert lit_pixels(narrow) > 0
    for x in range(8):  # nothing in the side margins
        assert narrow.get_at((x, 160))[:3] == (0, 0, 0)
        assert narrow.get_at((219 - x, 160))[:3] == (0, 0, 0)


def test_a_wider_screen_rewraps_the_pill_wider(clock, table):
    notice = Notice(BottomSlot(PillStyle(max_width=900)))
    notice.show("k", LONG)
    narrow = pygame.Surface((300, 200))
    notice.slot.draw(narrow)
    narrow_w = notice.slot._pill.get_width()
    notice.slot.draw(pygame.Surface((900, 200)))
    assert notice.slot._pill.get_width() > narrow_w


def test_a_word_longer_than_the_width_is_broken(clock):
    font = pygame.font.Font(None, 24)
    lines = wrap_text(font, "W" * 80, 150, 20)
    assert len(lines) > 1 and all(font.size(line)[0] <= 150 for line in lines)
    assert "".join(lines) == "W" * 80


def test_explicit_newlines_are_line_breaks_and_max_lines_still_holds():
    font = pygame.font.Font(None, 24)
    assert wrap_text(font, "One\nTwo", 500, 2) == ["One", "Two"]
    three = wrap_text(font, "One\nTwo\nThree", 500, 2)
    assert len(three) == 2 and three[1] == "Two…"


def test_the_ellipsis_follows_no_trailing_space():
    font = pygame.font.Font(None, 24)
    lines = wrap_text(font, "aaa bbb ccc ddd eee", font.size("aaa bbb")[0], 2)
    assert lines[-1].endswith("…") and " …" not in lines[-1]


def test_the_label_does_not_draw_what_a_notice_replaced(clock, table):
    slot = BottomSlot()
    label = ModeLabel(slot=slot)
    notice = Notice(slot)
    label.show("windowed")
    notice.show("k", "Careful")
    surface = pygame.Surface(SIZE)
    label.draw(surface)
    assert lit_pixels(surface) == 0
    notice.slot.draw(surface)
    assert lit_pixels(surface) > 0


def test_label_timing_and_slot_look_are_independent(clock, table):
    slot = BottomSlot()
    label = ModeLabel(slot=slot)  # no style: the slot's look is untouched
    slot.style = PillStyle(bottom_margin=77)
    assert label.style.bottom_margin == 77  # reads the slot's current look
    assert (label.style.hold_ms, label.style.fade_ms) == (1500, 300)
    label.hold_ms = 10
    slot.style = PillStyle(bottom_margin=55)  # a look change keeps the timing
    assert label.style.hold_ms == 10 and label.style.bottom_margin == 55
    label.show("windowed")
    clock["ms"] += 11 + 300
    assert label.opacity() == 0
    notice = Notice(slot)
    notice.show("k", "Hello")
    clock["ms"] += 5999
    assert notice.opacity() == 255  # the label's timing doesn't touch notices


def test_assigning_the_label_style_sets_timing_and_look(clock):
    label = ModeLabel()
    label.style = ModeLabelStyle(hold_ms=40, fade_ms=20, bottom_margin=90)
    assert (label.hold_ms, label.fade_ms) == (40, 20)
    assert label.slot.style.bottom_margin == 90


def _pill_colors(clock, table, antialias: bool) -> set[tuple[int, int, int]]:
    """Every color the pill draws on a flat screen, with an opaque background."""
    style = PillStyle(
        text_color=(255, 255, 255),
        background=(10, 20, 30, 255),
        antialias=antialias,
    )
    notice = Notice(BottomSlot(style))
    notice.show("k", "Hello, pixels")
    surface = pygame.Surface(SIZE)
    surface.fill((0, 0, 0))
    notice.slot.draw(surface)
    return {
        tuple(surface.get_at((x, y)))[:3]
        for x in range(SIZE[0])
        for y in range(SIZE[1])
    }


def test_pill_text_is_pixel_crisp_without_antialiasing(clock, table):
    colors = _pill_colors(clock, table, antialias=False)
    assert colors == {(0, 0, 0), (10, 20, 30), (255, 255, 255)}


def test_pill_text_is_antialiased_by_default(clock, table):
    assert PillStyle().antialias is True
    colors = _pill_colors(clock, table, antialias=True)
    assert len(colors - {(0, 0, 0), (10, 20, 30), (255, 255, 255)}) > 0
