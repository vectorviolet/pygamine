"""Unit tests for Mouse's named cursor states: the hardware cursor (scaled
image and hotspot per state and scale, no repeated set_cursor calls) and the
software fallback."""

from __future__ import annotations

import sys
import time

import pygame
import pytest

from pygamine import web
from pygamine.app.mouse import Mouse


@pytest.fixture
def set_cursor_calls(monkeypatch):
    """Records every pygame.mouse.set_cursor call; resets visibility."""
    calls: list[pygame.cursors.Cursor] = []
    monkeypatch.setattr(pygame.mouse, "set_cursor", calls.append)
    yield calls
    pygame.mouse.set_visible(True)


def _image(width, height, color=(255, 0, 0, 255)):
    surface = pygame.Surface((width, height), pygame.SRCALPHA)
    surface.fill(color)
    return surface


def _states():
    return {"normal": (_image(16, 16), (2, 3)), "hover": (_image(16, 16), (8, 8))}


def _hotspot(cursor):
    return cursor.data[0]


def _surface(cursor):
    return cursor.data[1]


# ── hardware path ───────────────────────────────────────────────────────


def test_cursor_state_is_none_until_set(set_cursor_calls):
    mouse = Mouse()
    mouse.set_cursors(_states(), software=False)
    assert mouse.cursor_state is None
    assert set_cursor_calls == []


def test_set_cursor_state_applies_unscaled_image_and_hotspot(set_cursor_calls):
    mouse = Mouse()
    mouse.set_cursors(_states(), software=False)
    mouse.set_cursor_state("normal")
    assert mouse.cursor_state == "normal"
    (cursor,) = set_cursor_calls
    assert _hotspot(cursor) == (2, 3)
    assert _surface(cursor).get_size() == (16, 16)


def test_initial_state_is_applied_immediately(set_cursor_calls):
    mouse = Mouse()
    mouse.set_cursors(_states(), software=False, initial="hover")
    assert mouse.cursor_state == "hover"
    assert _hotspot(set_cursor_calls[0]) == (8, 8)


def test_state_scaled_by_inverse_of_mouse_scale(set_cursor_calls):
    mouse = Mouse()
    mouse.scale = (0.5, 0.5)  # window is twice the design size
    mouse.set_cursors(_states(), software=False)
    mouse.set_cursor_state("normal")
    cursor = set_cursor_calls[-1]
    assert _hotspot(cursor) == (4, 6)
    assert _surface(cursor).get_size() == (32, 32)


def test_scaling_is_nearest_neighbor(set_cursor_calls):
    image = _image(2, 1, (0, 0, 0, 255))
    image.set_at((1, 0), (255, 255, 255, 255))
    mouse = Mouse()
    mouse.scale = (0.5, 0.5)
    mouse.set_cursors({"a": (image, (0, 0))}, software=False, initial="a")
    scaled = _surface(set_cursor_calls[-1])
    assert scaled.get_size() == (4, 2)
    assert tuple(scaled.get_at((1, 0)))[:3] == (0, 0, 0)
    assert tuple(scaled.get_at((2, 0)))[:3] == (255, 255, 255)


def test_fractional_scale_rounds_size_and_hotspot(set_cursor_calls):
    mouse = Mouse()
    mouse.scale = (1 / 1.5, 1 / 1.5)
    mouse.set_cursors(_states(), software=False, initial="normal")
    cursor = set_cursor_calls[-1]
    assert _surface(cursor).get_size() == (24, 24)
    assert _hotspot(cursor) == (3, 4)  # (2, 3) * 1.5 = (3, 4.5) -> 4


def test_integer_scale_rounds_factor(set_cursor_calls):
    mouse = Mouse()
    mouse.scale = (1 / 1.4, 1 / 1.4)
    mouse.set_cursors(_states(), software=False, integer_scale=True, initial="normal")
    assert _surface(set_cursor_calls[-1]).get_size() == (16, 16)
    mouse.scale = (1 / 2.6, 1 / 2.6)
    assert _surface(set_cursor_calls[-1]).get_size() == (48, 48)
    assert _hotspot(set_cursor_calls[-1]) == (6, 9)


def test_integer_scale_never_below_one():
    mouse = Mouse()
    mouse.scale = (4.0, 4.0)
    mouse.set_cursors(_states(), software=False, integer_scale=True)
    assert mouse.cursor_scale_factor == 1.0


def test_native_size_ignores_scale(set_cursor_calls):
    mouse = Mouse()
    mouse.scale = (0.5, 0.5)
    mouse.set_cursors(_states(), software=False, native_size=True, initial="normal")
    assert _surface(set_cursor_calls[-1]).get_size() == (16, 16)


def test_uneven_scale_uses_smaller_factor():
    mouse = Mouse()
    mouse.scale = (0.5, 0.25)
    mouse.set_cursors(_states(), software=False)
    assert mouse.cursor_scale_factor == 2.0


def test_no_repeated_set_cursor_when_unchanged(set_cursor_calls, monkeypatch):
    monkeypatch.setattr(pygame.mouse, "get_pos", lambda: (0, 0))
    mouse = Mouse()
    mouse.set_cursors(_states(), software=False)
    mouse.set_cursor_state("normal")
    mouse.set_cursor_state("normal")
    mouse.scale = (1.0, 1.0)
    mouse.update()
    assert len(set_cursor_calls) == 1
    mouse.set_cursor_state("hover")
    assert len(set_cursor_calls) == 2


def test_cursor_objects_are_cached_per_state_and_scale(set_cursor_calls):
    mouse = Mouse()
    mouse.set_cursors(_states(), software=False)
    mouse.set_cursor_state("normal")
    mouse.set_cursor_state("hover")
    mouse.set_cursor_state("normal")
    assert set_cursor_calls[0] is set_cursor_calls[2]


def test_rebuild_on_scale_change(set_cursor_calls):
    mouse = Mouse()
    mouse.set_cursors(_states(), software=False, initial="normal")
    mouse.scale = (0.5, 0.5)
    assert len(set_cursor_calls) == 2
    assert _surface(set_cursor_calls[1]).get_size() == (32, 32)
    mouse.scale = (0.5, 0.5)  # same window size again: nothing to do
    assert len(set_cursor_calls) == 2


def test_none_state_restores_system_cursor(set_cursor_calls):
    mouse = Mouse()
    mouse.set_cursors(_states(), software=False, initial="normal")
    mouse.set_cursor_state(None)
    assert mouse.cursor_state is None
    assert set_cursor_calls[-1].type == "system"
    assert set_cursor_calls[-1].data == (pygame.SYSTEM_CURSOR_ARROW,)


def test_unknown_state_raises_and_keeps_current(set_cursor_calls):
    mouse = Mouse()
    mouse.set_cursors(_states(), software=False, initial="normal")
    with pytest.raises(ValueError, match="nope"):
        mouse.set_cursor_state("nope")
    assert mouse.cursor_state == "normal"


def test_set_cursor_state_before_set_cursors_raises():
    with pytest.raises(ValueError):
        Mouse().set_cursor_state("normal")


def test_invalid_set_cursors_leaves_old_states(set_cursor_calls):
    mouse = Mouse()
    mouse.set_cursors(_states(), software=False, initial="normal")
    with pytest.raises(ValueError, match="hotspot"):
        mouse.set_cursors({"bad": (_image(4, 4), (4, 0))}, software=False)
    with pytest.raises(ValueError):
        mouse.set_cursors({}, software=False)
    with pytest.raises(ValueError, match="initial"):
        mouse.set_cursors(_states(), software=False, initial="nope")
    assert mouse.cursor_state == "normal"
    mouse.set_cursor_state("hover")
    assert mouse.cursor_state == "hover"


def test_set_cursors_loads_image_paths(set_cursor_calls, tmp_path):
    path = tmp_path / "cursor.png"
    pygame.image.save(_image(8, 8), path)
    mouse = Mouse()
    mouse.set_cursors({"a": (path, (1, 1))}, software=False, initial="a")
    assert _surface(set_cursor_calls[-1]).get_size() == (8, 8)


def test_set_cursor_image_still_works_alongside_states(set_cursor_calls):
    class Sprite:
        def __init__(self):
            self.rect = self
            self.drawn = []

        def set_position(self, pos):
            pass

        def draw(self, window):
            self.drawn.append(window)

    mouse = Mouse()
    sprite = Sprite()
    mouse.set_cursor_image(sprite)
    mouse.set_cursors(_states(), software=False)
    mouse.draw("window")
    assert sprite.drawn == ["window"]


# ── software fallback (web) ─────────────────────────────────────────────


@pytest.fixture
def web_canvas(monkeypatch):
    """Pretend to be the browser; `ratio[0]` is the canvas's displayed size
    over its internal size."""
    monkeypatch.setattr(sys, "platform", "emscripten")
    ratio = [1.0]
    monkeypatch.setattr(web, "canvas_display_ratio", lambda: ratio[0])
    return ratio


def test_web_defaults_to_hardware_path(set_cursor_calls, web_canvas):
    mouse = Mouse()
    mouse.set_cursors(_states(), initial="normal")
    assert len(set_cursor_calls) == 1
    assert pygame.mouse.get_visible() is True


def test_web_falls_back_to_software_when_the_browser_refuses(
    set_cursor_calls, web_canvas, monkeypatch
):
    def refuse(cursor):
        raise pygame.error("no color cursors")

    monkeypatch.setattr(pygame.mouse, "set_cursor", refuse)
    mouse = Mouse()
    mouse.set_cursors(_states(), initial="normal")
    assert pygame.mouse.get_visible() is False
    window = pygame.Surface((100, 100), pygame.SRCALPHA)
    mouse.position = (50, 60)
    mouse.draw(window)
    assert window.get_at((48, 57)) == (255, 0, 0, 255)


def test_web_cursor_scaled_by_displayed_canvas_size(set_cursor_calls, web_canvas):
    web_canvas[0] = 0.5  # 1920 px canvas shown 960 px wide
    mouse = Mouse()
    mouse.set_cursors(_states(), initial="normal")
    cursor = set_cursor_calls[-1]
    assert _surface(cursor).get_size() == (8, 8)
    assert _hotspot(cursor) == (1, 2)


def test_web_cursor_follows_window_scale_and_displayed_size(
    set_cursor_calls, web_canvas
):
    web_canvas[0] = 0.5
    mouse = Mouse()
    mouse.scale = (0.5, 0.5)  # twice the design size, shown at half: 1x
    mouse.set_cursors(_states(), initial="normal")
    assert _surface(set_cursor_calls[-1]).get_size() == (16, 16)


def test_web_integer_scale_rounds_after_the_displayed_ratio(
    set_cursor_calls, web_canvas
):
    web_canvas[0] = 0.5
    mouse = Mouse()
    mouse.scale = (1 / 3, 1 / 3)  # 3x window shown at half: 1.5 -> 2
    mouse.set_cursors(_states(), integer_scale=True, initial="normal")
    cursor = set_cursor_calls[-1]
    assert _surface(cursor).get_size() == (32, 32)
    assert _hotspot(cursor) == (4, 6)
    assert mouse.cursor_scale_factor == 2.0


def test_web_integer_scale_is_at_least_one(set_cursor_calls, web_canvas):
    web_canvas[0] = 0.25
    mouse = Mouse()
    mouse.set_cursors(_states(), integer_scale=True, initial="normal")
    assert _surface(set_cursor_calls[-1]).get_size() == (16, 16)


def test_web_native_size_is_relative_to_the_game(set_cursor_calls, web_canvas):
    web_canvas[0] = 0.5
    mouse = Mouse()
    mouse.scale = (0.5, 0.5)  # window size does not matter for native
    mouse.set_cursors(_states(), native_size=True, initial="normal")
    assert _surface(set_cursor_calls[-1]).get_size() == (8, 8)


def test_web_does_not_read_the_canvas_without_hardware_states(
    set_cursor_calls, web_canvas, monkeypatch
):
    def fail():
        raise AssertionError("no hardware cursor, no canvas read")

    monkeypatch.setattr(web, "canvas_display_ratio", fail)
    mouse = Mouse()
    mouse.scale = (0.5, 0.5)  # no states yet
    mouse.update()
    mouse.set_cursors(_states(), software=True, initial="normal")
    mouse.scale = (1.0, 1.0)
    mouse.update()


def test_web_cursor_rebuilt_when_the_displayed_size_changes(
    set_cursor_calls, web_canvas, monkeypatch
):
    clock = [100.0]
    monkeypatch.setattr(time, "monotonic", lambda: clock[0])
    mouse = Mouse()
    mouse.set_cursors(_states(), initial="normal")
    mouse.update()
    assert _surface(set_cursor_calls[-1]).get_size() == (16, 16)
    web_canvas[0] = 2.0  # entered fullscreen: no pygame event, only the poll sees it
    mouse.update()
    assert len(set_cursor_calls) == 1  # polled at most every half second
    clock[0] += 1.0
    mouse.update()
    assert _surface(set_cursor_calls[-1]).get_size() == (32, 32)
    count = len(set_cursor_calls)
    mouse.update()
    assert len(set_cursor_calls) == count  # unchanged size: no new cursor


def test_web_cursor_capped_at_128_px_with_proportional_hotspot(
    set_cursor_calls, web_canvas
):
    states = {"big": (_image(64, 32), (32, 16))}
    mouse = Mouse()
    mouse.scale = (0.25, 0.25)  # 4x: 256x128, over the cap
    mouse.set_cursors(states, initial="big")
    cursor = set_cursor_calls[-1]
    assert _surface(cursor).get_size() == (128, 64)
    assert _hotspot(cursor) == (64, 32)


def test_web_cursor_under_the_cap_is_not_clamped(set_cursor_calls, web_canvas):
    states = {"a": (_image(64, 64), (0, 0))}
    mouse = Mouse()
    mouse.scale = (0.5, 0.5)  # 2x: exactly 128
    mouse.set_cursors(states, initial="a")
    assert _surface(set_cursor_calls[-1]).get_size() == (128, 128)


def test_desktop_cursor_is_not_capped(set_cursor_calls):
    states = {"big": (_image(64, 32), (32, 16))}
    mouse = Mouse()
    mouse.scale = (0.25, 0.25)
    mouse.set_cursors(states, initial="big")
    assert _surface(set_cursor_calls[-1]).get_size() == (256, 128)


def test_desktop_ignores_the_canvas_display_ratio(set_cursor_calls, monkeypatch):
    def fail():
        raise AssertionError("desktop must not read the canvas")

    monkeypatch.setattr(web, "canvas_display_ratio", fail)
    mouse = Mouse()
    mouse.set_cursors(_states(), initial="normal")
    mouse.update()
    assert _surface(set_cursor_calls[-1]).get_size() == (16, 16)


def test_software_true_on_the_web_still_forces_software(set_cursor_calls, web_canvas):
    mouse = Mouse()
    mouse.set_cursors(_states(), software=True, initial="normal")
    assert set_cursor_calls == []
    assert pygame.mouse.get_visible() is False


def test_desktop_defaults_to_hardware_path(set_cursor_calls):
    mouse = Mouse()
    mouse.set_cursors(_states(), initial="normal")
    assert len(set_cursor_calls) == 1


def test_software_path_draws_image_at_position_minus_hotspot(set_cursor_calls):
    mouse = Mouse()
    mouse.set_cursors(_states(), software=True, initial="normal")
    mouse.position = (50, 60)
    window = pygame.Surface((100, 100), pygame.SRCALPHA)
    mouse.draw(window)
    assert window.get_at((48, 57)) == (255, 0, 0, 255)
    assert window.get_at((47, 57)) == (0, 0, 0, 0)
    assert window.get_at((48, 56)) == (0, 0, 0, 0)
    assert set_cursor_calls == []


def test_software_path_draws_nothing_without_state(set_cursor_calls):
    mouse = Mouse()
    mouse.set_cursors(_states(), software=True)
    window = pygame.Surface((100, 100), pygame.SRCALPHA)
    mouse.draw(window)
    assert window.get_bounding_rect().size == (0, 0)
    assert pygame.mouse.get_visible() is True


def test_software_path_draws_nothing_when_hidden(set_cursor_calls):
    mouse = Mouse()
    mouse.set_cursors(_states(), software=True, initial="normal")
    mouse.set_cursor_visible(False)
    window = pygame.Surface((100, 100), pygame.SRCALPHA)
    mouse.draw(window)
    assert window.get_bounding_rect().size == (0, 0)


def test_software_path_back_to_system_cursor_shows_os_cursor(set_cursor_calls):
    mouse = Mouse()
    mouse.set_cursors(_states(), software=True, initial="normal")
    assert pygame.mouse.get_visible() is False
    mouse.set_cursor_state(None)
    assert pygame.mouse.get_visible() is True


def test_hidden_cursor_stays_hidden_when_state_changes(set_cursor_calls):
    mouse = Mouse()
    mouse.set_cursor_visible(False)
    mouse.set_cursors(_states(), software=True, initial="normal")
    mouse.set_cursor_state(None)
    assert pygame.mouse.get_visible() is False


# -- regressions from review ------------------------------------------------


def test_second_set_cursors_without_initial_restores_the_arrow(set_cursor_calls):
    mouse = Mouse()
    mouse.set_cursors(_states(), software=False, initial="normal")
    mouse.set_cursors(_states(), software=False)
    assert set_cursor_calls[-1].type == "system"


def test_same_state_name_after_set_cursors_uses_the_new_image(set_cursor_calls):
    mouse = Mouse()
    mouse.set_cursors(_states(), software=False, initial="normal")
    mouse.set_cursors(
        {"normal": (_image(4, 4), (0, 0))}, software=False, initial="normal"
    )
    assert _surface(set_cursor_calls[-1]).get_size() == (4, 4)


def test_showing_the_cursor_again_keeps_os_cursor_hidden_on_software_path(
    set_cursor_calls,
):
    mouse = Mouse()
    mouse.set_cursors(_states(), software=True, initial="normal")
    mouse.set_cursor_visible(False)
    mouse.set_cursor_visible(True)
    assert pygame.mouse.get_visible() is False  # the software image is drawn
    window = pygame.Surface((100, 100), pygame.SRCALPHA)
    mouse.position = (50, 60)
    mouse.draw(window)
    assert window.get_at((48, 57)) == (255, 0, 0, 255)


def test_showing_the_cursor_with_no_state_shows_the_system_cursor(set_cursor_calls):
    mouse = Mouse()
    mouse.set_cursors(_states(), software=True)
    mouse.set_cursor_visible(False)
    mouse.set_cursor_visible(True)
    assert pygame.mouse.get_visible() is True


def test_hardware_to_software_switch_resets_arrow_and_hides_os_cursor(set_cursor_calls):
    mouse = Mouse()
    mouse.set_cursors(_states(), software=False, initial="normal")
    mouse.set_cursors(_states(), software=True, initial="normal")
    assert set_cursor_calls[-1].type == "system"
    assert pygame.mouse.get_visible() is False


def test_software_to_hardware_switch_shows_os_cursor(set_cursor_calls):
    mouse = Mouse()
    mouse.set_cursors(_states(), software=True, initial="normal")
    mouse.set_cursors(_states(), software=False, initial="normal")
    assert pygame.mouse.get_visible() is True
    assert _surface(set_cursor_calls[-1]).get_size() == (16, 16)


def test_hardware_cursor_waits_for_the_display(set_cursor_calls, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(pygame.display, "get_init", lambda: False)
        mouse = Mouse()
        mouse.set_cursors(_states(), software=False, initial="normal")
        mouse.update()
        assert set_cursor_calls == []
    mouse.update()
    assert len(set_cursor_calls) == 1
    assert _hotspot(set_cursor_calls[0]) == (2, 3)


def test_hardware_failure_falls_back_to_software_with_warning(monkeypatch, caplog):
    def refuse(cursor):
        raise pygame.error("no color cursors")

    monkeypatch.setattr(pygame.mouse, "set_cursor", refuse)
    mouse = Mouse()
    mouse.set_cursors(_states(), software=False, initial="normal")
    assert "no color cursors" in caplog.text
    assert pygame.mouse.get_visible() is False
    mouse.position = (50, 60)
    window = pygame.Surface((100, 100), pygame.SRCALPHA)
    mouse.draw(window)
    assert window.get_at((48, 57)) == (255, 0, 0, 255)
    pygame.mouse.set_visible(True)
