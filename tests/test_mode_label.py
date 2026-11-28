"""The F11 window-mode label: text, timing, restart, switches, web."""

from __future__ import annotations

import pygame
import pytest

from pygamine.app import mode_label
from pygamine.app.mode_label import ModeLabel, ModeLabelStyle, mode_text
from pygamine.util.localization import Localization
from test_application import _TrackedApp

SIZE = (400, 300)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    now = {"ms": 1000}
    monkeypatch.setattr(pygame.time, "get_ticks", lambda: now["ms"])
    return now


@pytest.fixture
def table(monkeypatch: pytest.MonkeyPatch, tmp_path) -> Localization:
    """A localization with a Turkish table that only knows "fullscreen"."""
    (tmp_path / "en.yaml").write_text("_meta: {name: English}\nx: y\n")
    (tmp_path / "tr.yaml").write_text(
        "_meta: {name: Turkce}\nx: y\nwindow_mode: {fullscreen: TAM EKRAN}\n"
    )
    loc = Localization()
    loc.load(tmp_path)
    monkeypatch.setattr(mode_label, "localization", loc)
    return loc


def lit_pixels(surface: pygame.Surface) -> int:
    return sum(
        surface.get_at((x, y))[:3] != (0, 0, 0)
        for x in range(surface.get_width())
        for y in range(surface.get_height())
    )


def test_text_per_mode_falls_back_to_english(table):
    assert mode_text("fullscreen") == "Fullscreen"
    assert mode_text("windowed") == "Windowed"
    assert mode_text("borderless") == "Borderless"


def test_text_comes_from_the_game_language_file_when_it_has_the_key(table):
    table.set_language("tr")
    assert mode_text("fullscreen") == "TAM EKRAN"
    assert mode_text("windowed") == "Windowed"  # key missing everywhere: fallback


def test_fully_visible_for_the_hold_then_fades_then_expires(clock):
    label = ModeLabel(ModeLabelStyle(hold_ms=1500, fade_ms=300))
    assert label.opacity() == 0
    label.show("windowed")
    assert label.text == "Windowed"
    clock["ms"] += 1499
    assert label.opacity() == 255
    clock["ms"] += 1 + 150  # halfway through the fade
    assert 120 <= label.opacity() <= 135
    clock["ms"] += 150
    assert label.opacity() == 0


def test_showing_again_restarts_the_timer_with_the_new_text(clock):
    label = ModeLabel()
    label.show("fullscreen")
    clock["ms"] += 1700  # mid fade
    assert 0 < label.opacity() < 255
    label.show("borderless")
    assert label.text == "Borderless"
    assert label.opacity() == 255


def test_disabled_label_shows_and_draws_nothing(clock):
    label = ModeLabel()
    label.enabled = False
    label.show("fullscreen")
    surface = pygame.Surface(SIZE)
    label.draw(surface)
    assert label.opacity() == 0
    assert lit_pixels(surface) == 0


def test_draws_a_pill_at_the_bottom_center_that_fades_out(clock):
    label = ModeLabel()
    label.show("windowed")
    surface = pygame.Surface(SIZE)
    label.draw(surface)
    xs, ys = [], []
    for x in range(SIZE[0]):
        for y in range(SIZE[1]):
            if surface.get_at((x, y))[:3] != (0, 0, 0):
                xs.append(x)
                ys.append(y)
    assert xs
    assert abs((min(xs) + max(xs)) / 2 - SIZE[0] / 2) <= 1  # centered
    assert max(ys) <= SIZE[1] - 40  # the 40 px margin
    assert max(ys) > SIZE[1] - 80  # near the bottom
    clock["ms"] += 1500 + 300
    faded = pygame.Surface(SIZE)
    label.draw(faded)
    assert lit_pixels(faded) == 0


def test_style_is_replaceable_without_subclassing(clock):
    label = ModeLabel()
    label.style = ModeLabelStyle(bottom_margin=100, background=(255, 0, 0, 255))
    label.show("windowed")
    surface = pygame.Surface(SIZE)
    label.draw(surface)
    ys = [y for y in range(SIZE[1]) if surface.get_at((SIZE[0] // 2, y))[0] > 0]
    assert max(ys) <= SIZE[1] - 100


def test_f11_on_desktop_shows_the_new_mode(clock, table):
    app = _TrackedApp()
    app.set_windowed()
    app._handle_core_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F11))
    assert app.mode_label.text == mode_text(app.window_mode)
    first = app.mode_label.text
    clock["ms"] += 500
    app._handle_core_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F11))
    assert app.mode_label.text == mode_text(app.window_mode) != first
    assert app.mode_label.opacity() == 255  # restarted


def test_f11_on_the_web_shows_the_label_when_the_browser_has_switched(
    browser, clock, table
):
    app = _TrackedApp()
    f11 = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F11)
    app._handle_core_event(f11)
    app._frame()
    assert app.mode_label.opacity() == 0  # requested, not happened yet
    browser.settle()
    app._frame()
    assert app.mode_label.text == "Fullscreen"
    assert app.mode_label.opacity() == 255
    clock["ms"] += 3000
    app._handle_core_event(f11)
    browser.settle()
    app._frame()
    assert app.mode_label.text == "Windowed"


def test_the_label_is_only_the_f11_handlers_job(clock, table):
    app = _TrackedApp()
    app.cycle_window_mode()
    assert app.mode_label.opacity() == 0


def test_the_pill_is_built_once_per_show_not_per_frame(clock, monkeypatch):
    builds = []
    real_font = pygame.font.Font
    monkeypatch.setattr(
        pygame.font, "Font", lambda *a: builds.append(a) or real_font(*a)
    )
    label = ModeLabel()
    label.show("windowed")
    surface = pygame.Surface(SIZE)
    for _ in range(5):
        clock["ms"] += 100
        label.draw(surface)
    assert len(builds) == 1
    label.show("fullscreen")
    assert len(builds) == 1  # built when first drawn, not in show()
    label.draw(surface)
    label.draw(surface)
    assert len(builds) == 2


def test_replacing_the_style_rebuilds_the_pill(clock):
    label = ModeLabel()
    label.show("windowed")
    label.style = ModeLabelStyle(bottom_margin=100, background=(255, 0, 0, 255))
    surface = pygame.Surface(SIZE)
    label.draw(surface)
    assert surface.get_at((SIZE[0] // 2, SIZE[1] - 101))[0] > 0


def test_text_keys_list_every_key_the_label_reads():
    assert ModeLabel.TEXT_KEYS == (
        "window_mode.fullscreen",
        "window_mode.borderless",
        "window_mode.windowed",
    )


def test_the_frame_draws_the_label_last_and_real_time_passes_while_paused(clock, table):
    app = _TrackedApp()
    app.mode_label.show("windowed")
    app.window.fill((0, 0, 0))
    app._frame()
    assert lit_pixels(app.window) > 0
    clock["ms"] += 5000
    app.window.fill((0, 0, 0))
    app._frame()
    assert lit_pixels(app.window) == 0


def test_the_label_can_be_disabled_on_the_application(clock, table):
    app = _TrackedApp()
    app.mode_label.enabled = False
    app._handle_core_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F11))
    assert app.mode_label.opacity() == 0
