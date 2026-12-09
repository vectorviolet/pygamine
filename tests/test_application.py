"""Unit tests for Application: the base game-loop class every project's
Game class extends.

Constructs real Application instances against the dummy SDL driver rather
than mocking pygame.display/mixer wholesale -- this is deliberately an
integration-style test of the loop wiring itself. sys.exit and pygame.quit
are monkeypatched wherever exit() is exercised, since calling them for real
would tear down the shared pygame session for every later test in the suite.
"""

from __future__ import annotations

import os
import platform
import sys

import pygame
import pytest

from pygamine.app.application import WINDOW_MARGIN, Application, fit_rect
from conftest import FakeWindow
from pygamine import web
from pygamine.app.debug import Debug
from pygamine.app.mouse import Mouse
from pygamine.ecs.game_object import GameObject
from pygamine.panels.panel_manager import PanelManager


class _TrackedApp(Application):
    def __init__(self, **kwargs):
        self.handled_events = []
        self.update_calls = 0
        self.draw_calls = 0
        self.draw_debug_calls = 0
        super().__init__(size=(320, 240), title="Test App", fps=0, **kwargs)

    def handle_event(self, event):
        self.handled_events.append(event)

    def update(self):
        self.update_calls += 1

    def draw(self):
        self.draw_calls += 1

    def draw_debug(self):
        self.draw_debug_calls += 1


@pytest.fixture
def no_real_exit(monkeypatch) -> dict[str, int]:
    """Prevent exit()'s real side effects (pygame.quit tears down the shared
    session; sys.exit raises SystemExit) while still letting us observe that
    they were requested."""
    calls = {"pygame_quit": 0, "sys_exit": 0}
    monkeypatch.setattr(
        pygame,
        "quit",
        lambda: calls.__setitem__("pygame_quit", calls["pygame_quit"] + 1),
    )
    monkeypatch.setattr(
        sys, "exit", lambda: calls.__setitem__("sys_exit", calls["sys_exit"] + 1)
    )
    return calls


# ── construction ───────────────────────────────────────────────────────────


def test_init_stores_basic_attributes():
    app = _TrackedApp()
    assert app._fps == 0
    assert isinstance(app.mouse, Mouse)
    assert app._is_fullscreen is True  # __init__ ends by calling set_fullscreen()


def test_init_sizes_the_canvas_to_match_the_real_display_1to1():
    """No fixed design resolution any more -- self.window is rebuilt to
    exactly match display_surface (fullscreen_size, since __init__ ends in
    set_fullscreen()), not the constructor's `size` hint."""
    app = _TrackedApp()
    assert app.size == app.fullscreen_size
    assert app.window.get_size() == app.fullscreen_size
    assert app.window.get_size() == app.display_surface.get_size()


def test_init_uses_injected_mouse_instead_of_default():
    custom_mouse = Mouse()
    app = _TrackedApp(mouse=custom_mouse)
    assert app.mouse is custom_mouse


def test_init_sets_window_title():
    _TrackedApp()
    assert Application.get_title() == "Test App"


def test_init_stores_fullscreen_and_windowed_size():
    app = _TrackedApp()
    assert app.windowed_size == (320, 240)  # the constructor's `size` hint
    assert app.fullscreen_size == (app.fullscreen_width, app.fullscreen_height)


def test_center_window_sets_sdl_env_var():
    _TrackedApp()
    assert os.environ["SDL_VIDEO_CENTERED"] == "1"


# ── set_size / set_windowed / set_fullscreen ──────────────────────────────────


def test_set_size_updates_size_width_height():
    app = _TrackedApp()
    app.set_size((100, 200))
    assert app.size == (100, 200)
    assert app.width == 100
    assert app.height == 200


def test_width_and_height_follow_size():
    app = _TrackedApp()
    app.size = (640, 360)
    assert (app.width, app.height) == (640, 360)


def test_init_creates_keys_before_the_first_frame():
    app = _TrackedApp()
    assert app.keys == pygame.key.get_pressed()


def test_init_creates_display_surface():
    app = _TrackedApp()
    assert isinstance(app.display_surface, pygame.Surface)


def test_set_fullscreen_and_set_windowed_size_the_canvas_to_their_own_actual_size():
    """set_windowed() and set_fullscreen() each rebuild self.window to match
    whatever physical size *that* mode actually uses -- `.size` tracks the
    real current canvas, not a fixed authored resolution. They differ in
    `.display_surface`'s size/flags and in `._is_fullscreen`, and now also
    in `.size`/`.window` itself."""
    app = _TrackedApp()

    app.set_windowed()
    assert app.size == app.display.windowed_physical_size()
    assert app.window.get_size() == app.display_surface.get_size()
    assert app._is_fullscreen is False

    app.set_fullscreen()
    assert app.size == app.fullscreen_size
    assert app.window.get_size() == app.display_surface.get_size()
    assert app._is_fullscreen is True


def test_set_fullscreen_display_surface_matches_real_screen_size():
    app = _TrackedApp()
    assert app.display_surface.get_size() == app.fullscreen_size


def _pin_dimensions(
    app, *, windowed: tuple[int, int], fullscreen: tuple[int, int]
) -> None:
    """Dummy-driver pygame.display.Info() reflects whatever mode the *last*
    set_mode() call in this pytest session requested, not a fixed native
    desktop size -- so tests can't rely on its value being consistent
    across runs/ordering. Pin both sizes directly instead."""
    app.windowed_size = app.windowed_width, app.windowed_height = windowed
    app.fullscreen_size = app.fullscreen_width, app.fullscreen_height = fullscreen


def test_windowed_physical_size_shrinks_to_fit_with_margin_when_preferred_size_exceeds_screen():
    """Requesting a preferred windowed size bigger than the screen must
    shrink -- with room to spare for window chrome -- rather than requesting
    a window larger than the screen (the original bug: an oversized bordered
    window has its title bar pushed off-screen and looks indistinguishable
    from fullscreen)."""
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(2000, 1500), fullscreen=(1024, 768))

    physical_size = app.display.windowed_physical_size()

    assert physical_size[0] < app.fullscreen_width
    assert physical_size[1] < app.fullscreen_height
    assert physical_size == (
        819,
        614,
    )  # round(2000 * 0.8*1024/2000), round(1500 * 0.8*768/1500)


def test_windowed_physical_size_never_exceeds_the_preferred_size():
    """When the preferred windowed size already comfortably fits the screen,
    windowed mode should use it as-is rather than upscaling it."""
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(320, 240), fullscreen=(1024, 768))

    assert app.display.windowed_physical_size() == (320, 240)


def test_set_windowed_sets_display_surface_to_windowed_physical_size():
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(2000, 1500), fullscreen=(1024, 768))

    app.set_windowed()

    assert app.display_surface.get_size() == app.display.windowed_physical_size()
    assert app.display_surface.get_size() != (2000, 1500)


def test_set_windowed_and_set_fullscreen_keep_mouse_scale_at_identity():
    """self.window is always rebuilt to exactly match display_surface, so
    the physical->logical mouse scale factor is always 1:1 now -- there's
    no separate "design resolution" for real mouse coordinates to be
    rescaled against."""
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(2000, 1500), fullscreen=(1024, 768))

    app.set_windowed()
    assert app.mouse.scale == (1.0, 1.0)

    app.set_fullscreen()
    assert app.mouse.scale == (1.0, 1.0)


def test_sync_mouse_scale_is_a_noop_without_a_mouse():
    app = _TrackedApp(mouse=None)
    app.set_windowed()  # must not raise with no mouse object
    app.set_fullscreen()


# ── fixed_aspect: letterboxing/pillarboxing instead of matching the display ──
#
# fixed_aspect=True locks self.window to the design resolution (`size`,
# cached as windowed_size) regardless of the real display's own shape --
# the opposite default from fixed_aspect=False (self.window always matches
# the display's aspect, see above). fit_rect/_present/_sync_mouse_scale
# then center the locked-aspect window inside the display with black bars,
# rather than either distorting it (naive stretch) or letting extra world
# space show through on a mismatched monitor.
#
# _TrackedApp always constructs with size=(320, 240) -- a 4:3 design
# resolution -- so self.window is already locked there once fixed_aspect
# is on. Rather than going through set_windowed()/set_fullscreen() (the dummy SDL
# driver ignores an arbitrary FULLSCREEN size, and set_windowed()'s own
# windowed-mode margin/fit math would entangle the numbers), these assign
# display_surface directly to a Surface of the desired physical size and
# re-run just _sync_mouse_scale() -- the same thing either real entry point
# calls after a mode/resolution change -- to exercise the letterbox math in
# isolation against a known display size.


def _set_display_surface(app, size: tuple[int, int]) -> None:
    app.display_surface = pygame.Surface(size)


def test_sync_mouse_scale_accounts_for_the_pillarbox_offset():
    app = _TrackedApp(fixed_aspect=True)
    _set_display_surface(app, (1600, 900))

    app.display._sync_mouse_scale()

    assert app.mouse.offset == (200, 0)
    assert app.mouse.scale == (320 / 1200, 240 / 900)


def test_present_pillarboxes_instead_of_stretching_under_fixed_aspect():
    app = _TrackedApp(fixed_aspect=True)
    _set_display_surface(app, (1600, 900))
    app.window.fill((10, 20, 30))

    app._present()

    # bars outside the fitted rect (x < 200 or x >= 1400) stay black
    assert app.display_surface.get_at((0, 0))[:3] == (0, 0, 0)
    assert app.display_surface.get_at((1599, 0))[:3] == (0, 0, 0)
    # inside the fitted rect shows the scaled window content, not distorted
    assert app.display_surface.get_at((800, 450))[:3] == (10, 20, 30)


def test_present_is_a_plain_scale_with_no_bars_when_aspect_already_matches():
    app = _TrackedApp(fixed_aspect=True)
    _set_display_surface(app, (1280, 960))
    app.window.fill((10, 20, 30))

    app._present()

    assert app.display_surface.get_at((0, 0))[:3] == (10, 20, 30)


def test_fixed_aspect_defaults_to_false():
    app = _TrackedApp()
    assert app.fixed_aspect is False


def test_without_fixed_aspect_window_still_always_matches_the_display():
    """Regression guard: fixed_aspect=False (the default) must keep the
    existing behavior from the section above -- self.window always matches
    display_surface, never letterboxed."""
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(320, 240), fullscreen=(1600, 900))

    app.set_fullscreen()

    assert app.window.get_size() == app.display_surface.get_size()
    assert app.mouse.offset == (0.0, 0.0)


# ── resolution picker (available_resolutions / set_resolution / cycle) ──


def test_resolution_reflects_auto_fit_before_any_explicit_pick():
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(2000, 1500), fullscreen=(1024, 768))

    assert app.resolution == app.display.windowed_physical_size() == (819, 614)


def test_resolution_reflects_an_explicit_pick_even_while_fullscreen():
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(1920, 1080), fullscreen=(1920, 1080))

    app.set_resolution((1280, 720))
    app.set_fullscreen()

    assert app.resolution == (1280, 720)


def test_available_resolutions_filters_to_what_fits_with_margin():
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(1920, 1080), fullscreen=(1920, 1080))

    assert app.available_resolutions() == [
        (1024, 576),
        (1152, 648),
        (1280, 720),
        (1280, 800),
        (1366, 768),
        (1536, 864),
    ]


def test_available_resolutions_always_includes_the_current_selection():
    """A resolution outside COMMON_RESOLUTIONS (e.g. picked previously, or
    an odd design resolution) must never silently disappear from the list
    the player is choosing from."""
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(1920, 1080), fullscreen=(1920, 1080))
    app.set_resolution((999, 555))

    assert (999, 555) in app.available_resolutions()


def test_set_resolution_does_not_switch_mode_from_fullscreen():
    """Window mode and resolution are independent settings -- picking a
    resolution while fullscreen (or borderless) must not force a switch to
    windowed. The pick is still remembered (see the "overrides" test below)
    for whenever windowed mode is next entered."""
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(1920, 1080), fullscreen=(1920, 1080))
    assert app._is_fullscreen is True
    display_size_before = app.display_surface.get_size()

    app.set_resolution((1024, 576))

    assert app._is_fullscreen is True
    assert (
        app.display_surface.get_size() == display_size_before
    )  # untouched -- still fullscreen


def test_set_resolution_resizes_immediately_when_already_windowed():
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(1920, 1080), fullscreen=(1920, 1080))
    app.set_windowed()

    app.set_resolution((1024, 576))

    assert app._window_mode == "windowed"
    assert app.display_surface.get_size() == (1024, 576)


def test_set_resolution_overrides_the_automatic_fit_calculation():
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(1920, 1080), fullscreen=(1920, 1080))

    app.set_resolution((1280, 720))
    app.set_fullscreen()
    app.set_windowed()  # a later plain set_windowed() must keep using the explicit choice

    assert app.display_surface.get_size() == (1280, 720)


def test_clear_resolution_override_reverts_to_auto_fit():
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(1920, 1080), fullscreen=(1920, 1080))
    app.set_resolution((1280, 720))

    app.clear_resolution_override()

    assert app.resolution == app.display.auto_windowed_physical_size()


def test_clear_resolution_override_does_not_resize_the_current_window():
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(1920, 1080), fullscreen=(1920, 1080))
    app.set_windowed()
    app.set_resolution((1280, 720))

    app.clear_resolution_override()

    assert app.display_surface.get_size() == (
        1280,
        720,
    )  # unchanged until the next set_windowed()/F11


def test_cycle_resolution_advances_through_the_sorted_list():
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(1920, 1080), fullscreen=(1920, 1080))
    app.set_windowed()
    options = app.available_resolutions()

    first = app.cycle_resolution(1)

    assert first == options[0]
    assert app.display_surface.get_size() == first
    assert app._is_fullscreen is False

    second = app.cycle_resolution(1)
    assert second == options[1]


def test_cycle_resolution_does_not_switch_mode_from_fullscreen():
    """Same independence as set_resolution() -- cycling while
    fullscreen updates the remembered pick without resizing or switching
    mode."""
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(1920, 1080), fullscreen=(1920, 1080))
    options = app.available_resolutions()
    display_size_before = app.display_surface.get_size()

    first = app.cycle_resolution(1)

    assert first == options[0]
    assert app.resolution == options[0]
    assert app._is_fullscreen is True
    assert app.display_surface.get_size() == display_size_before


def test_cycle_resolution_wraps_around_in_both_directions():
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(1920, 1080), fullscreen=(1920, 1080))
    options = app.available_resolutions()
    starting = app.display.auto_windowed_physical_size()

    last = starting
    for _ in range(len(options)):
        last = app.cycle_resolution(1)
    assert last == starting  # a full lap forward returns to the starting resolution

    back = app.cycle_resolution(-1)
    assert back == options[(options.index(starting) - 1) % len(options)]


# ── window settings persistence (restore/window_settings/reset) ────────
#
# Extracted after chokepoint and standoff both grew the exact same three
# methods independently around a SaveStore-backed settings dict.


def test_window_settings_reports_the_current_mode_and_the_picked_resolution():
    app = _TrackedApp()
    app.set_windowed()

    assert app.window_settings() == {"window_mode": "windowed"}  # no pick, no size

    app.set_resolution((640, 480))

    assert app.window_settings() == {
        "window_mode": "windowed",
        "window_size": [640, 480],
    }


def test_restore_window_settings_applies_a_saved_windowed_mode_and_size():
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(320, 240), fullscreen=(1920, 1080))

    app.restore_window_settings({"window_mode": "windowed", "window_size": [640, 480]})

    assert app._window_mode == "windowed"
    assert app.resolution == (640, 480)
    assert app.display_surface.get_size() == (640, 480)


def test_restore_window_settings_applies_a_saved_borderless_mode():
    app = _TrackedApp()

    app.restore_window_settings({"window_mode": "borderless"})

    assert app._window_mode == "borderless"


def test_restore_window_settings_defaults_to_fullscreen_when_nothing_saved():
    app = _TrackedApp()

    app.restore_window_settings({})

    assert app._window_mode == "fullscreen"


def test_restore_window_settings_defaults_to_fullscreen_for_an_unknown_mode():
    app = _TrackedApp()

    app.restore_window_settings({"window_mode": "some_future_mode"})

    assert app._window_mode == "fullscreen"


def test_window_settings_round_trips_through_restore_window_settings():
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(320, 240), fullscreen=(1920, 1080))
    app.set_resolution((800, 600))
    app.set_windowed()
    saved = app.window_settings()

    app2 = _TrackedApp()
    _pin_dimensions(app2, windowed=(320, 240), fullscreen=(1920, 1080))
    app2.restore_window_settings(saved)

    assert app2._window_mode == app._window_mode
    assert app2.resolution == app.resolution


def test_reset_window_settings_returns_to_fullscreen_with_no_override():
    app = _TrackedApp()
    app.set_resolution((640, 480))
    app.set_windowed()
    assert app._window_mode == "windowed"

    app.reset_window_settings()

    assert app._window_mode == "fullscreen"
    assert app.display._resolution_override is None


# ── fit_rect (pure geometry) ────────────────────────────────────────────


@pytest.mark.parametrize(
    ("src", "dst", "expected"),
    [
        ((320, 240), (1600, 900), pygame.Rect(200, 0, 1200, 900)),  # pillarbox
        ((320, 240), (800, 900), pygame.Rect(0, 150, 800, 600)),  # letterbox
        ((320, 240), (1280, 960), pygame.Rect(0, 0, 1280, 960)),  # exact fit
        ((320, 240), (320, 240), pygame.Rect(0, 0, 320, 240)),  # identity
        ((1920, 1080), (960, 960), pygame.Rect(0, 210, 960, 540)),  # downscale
    ],
)
def test_fit_rect_function_aspect_cases(src, dst, expected):
    assert fit_rect(src, dst) == expected


@pytest.mark.parametrize("bad", [(0, 240), (320, 0)])
def test_fit_rect_rejects_a_zero_sized_source(bad):
    with pytest.raises(AssertionError, match="source size"):
        fit_rect(bad, (800, 600))


def test_fit_rect_rejects_a_zero_sized_target():
    with pytest.raises(AssertionError, match="target size"):
        fit_rect((320, 240), (0, 600))


def test_window_margin_bounds_windowed_size_and_available_resolutions():
    app = _TrackedApp()
    app.fullscreen_width = app.fullscreen_height = 1000
    max_w = WINDOW_MARGIN * app.fullscreen_width
    max_h = WINDOW_MARGIN * app.fullscreen_height

    # The preferred 320x240 fits inside the margin, so it is used unchanged;
    # an oversized preference is shrunk until it fits exactly.
    assert app.display.windowed_physical_size() == (320, 240)
    app.windowed_width, app.windowed_height = 2000, 1000
    w, h = app.display.windowed_physical_size()
    assert w == max_w and h <= max_h

    resolutions = app.available_resolutions()
    assert (1024, 576) not in resolutions  # 1024 > 0.8 * 1000
    assert (1024, 576) not in resolutions and (3840, 2160) not in resolutions
    assert all(
        r == app.resolution or (r[0] <= max_w and r[1] <= max_h) for r in resolutions
    )


# ── window_mode / set_window_mode ───────────────────────────────────────


@pytest.mark.parametrize("mode", Application.WINDOW_MODES)
def test_set_window_mode_applies_every_mode(mode):
    app = _TrackedApp()
    app.set_window_mode(mode)
    assert app.window_mode == mode


def test_set_window_mode_rejects_an_invalid_mode():
    app = _TrackedApp()
    with pytest.raises(ValueError):
        app.set_window_mode("maximized")
    assert app.window_mode == "fullscreen"


def test_window_mode_is_read_only():
    app = _TrackedApp()
    with pytest.raises(AttributeError):
        app.window_mode = "windowed"  # type: ignore[misc]


def test_window_mode_is_current_inside_rebuild(monkeypatch):
    seen = []
    app = _TrackedApp()
    real = app.display._rebuild_window_surface

    def spy():
        seen.append(app.window_mode)
        real()

    monkeypatch.setattr(app.display, "_rebuild_window_surface", spy)
    app.set_window_mode("borderless")
    app.set_window_mode("windowed")
    assert seen == ["borderless", "windowed"]


def test_set_window_mode_validates_against_window_modes():
    class _NoFullscreen(_TrackedApp):
        WINDOW_MODES = ("borderless", "windowed")

    app = _NoFullscreen()
    with pytest.raises(ValueError):
        app.set_window_mode("fullscreen")
    app.restore_window_settings({"window_mode": "bogus"})
    assert app.window_mode == "borderless"


def test_cycle_and_restore_go_through_set_window_mode(monkeypatch):
    app = _TrackedApp()
    calls = []
    real = app.display.set_window_mode

    def spy(mode):
        calls.append(mode)
        real(mode)

    monkeypatch.setattr(app.display, "set_window_mode", spy)

    app.cycle_window_mode()
    app.restore_window_settings({"window_mode": "windowed"})
    app.restore_window_settings({"window_mode": "bogus"})

    assert calls == ["borderless", "windowed", "bogus", "fullscreen"]


# ── _handle_core_event: debug toggle, F11, escape/quit -> exit ──────────


def test_f1_toggles_debug_mode():
    app = _TrackedApp()
    assert app._is_in_debug_mode is False

    app._handle_core_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F1))
    assert app._is_in_debug_mode is True

    app._handle_core_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F1))
    assert app._is_in_debug_mode is False


def test_frame_records_frame_stats_every_frame():
    app = _TrackedApp()
    app._frame()  # starts the frame clock
    app._frame()
    app._frame()

    assert app.frame_stats.frame_count == 2
    assert app.frame_stats.fps is not None


def test_frame_draws_the_frame_stats_panel_only_in_debug_mode():
    app = _TrackedApp()
    app.window.fill((0, 0, 0))
    top_right = (app.window.get_width() - 12, 10)  # on the panel's border

    app._frame()
    assert app.window.get_at(top_right) == (0, 0, 0, 255)

    app._is_in_debug_mode = True
    app._frame()
    assert app.window.get_at(top_right) == pygame.Color("white")
    assert app.draw_debug_calls == 1  # the game's own hook still runs


def test_frame_draws_the_mouse_on_top_of_the_debug_panels():
    order = []
    app = _TrackedApp()
    app._is_in_debug_mode = True
    app.draw_debug = lambda: order.append("debug")  # type: ignore[method-assign]
    app.draw_mouse = lambda: order.append("mouse")  # type: ignore[method-assign]

    app._frame()

    assert order == ["debug", "mouse"]


class _PanelApp(_TrackedApp):
    """A game like Chokepoint: a PanelManager in `self.panel_manager`."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.panel_manager = PanelManager(starting_tab="menu")
        self.button = GameObject("play")
        self.button.rect.topleft = (100, 100)
        self.button.rect.size = (80, 30)
        self.panel_manager.add_object("menu", "play", self.button)
        self.border_calls = 0

    def draw_debug_borders(self):
        self.border_calls += 1
        Debug.draw_rect(self.window, (10, 200, 20, 20), (255, 0, 0))

    def debug_lines(self):
        return ["Enemies: 7"]


def _press(app, key):
    app._handle_core_event(pygame.event.Event(pygame.KEYDOWN, key=key))


def test_f2_toggles_the_borders_separately_from_f1():
    app = _TrackedApp()
    assert app._show_debug_borders is False

    _press(app, pygame.K_F2)
    assert app._show_debug_borders is True
    assert app._is_in_debug_mode is False

    _press(app, pygame.K_F1)
    assert app._is_in_debug_mode is True
    _press(app, pygame.K_F2)
    assert app._show_debug_borders is False
    assert app._is_in_debug_mode is True


def test_the_borders_outline_the_current_panels_objects_and_run_the_game_hook():
    app = _PanelApp()
    app.window.fill((0, 0, 0))
    _press(app, pygame.K_F2)

    app._frame()

    assert app.window.get_at((100, 100)) == Debug.GIZMO_COLOR
    assert app.window.get_at((10, 200)) == (255, 0, 0)  # the game's own outline
    assert app.border_calls == 1
    assert app.draw_debug_calls == 0  # F1 is off: its hook does not run


def test_the_object_under_the_mouse_is_highlighted():
    app = _PanelApp()
    app.mouse.update = lambda: None  # type: ignore[method-assign]  # keep the position
    app.mouse.position = (120, 110)
    _press(app, pygame.K_F2)

    app._frame()

    assert app.window.get_at((100, 100)) == Debug.HOVER_COLOR


def test_nothing_is_drawn_or_built_while_both_keys_are_off(monkeypatch):
    app = _PanelApp()

    def fail(*args, **kwargs):
        raise AssertionError("the debug overlays must not run")

    monkeypatch.setattr(Debug, "collect_objects", fail)
    monkeypatch.setattr(Debug, "draw_borders", fail)
    app.draw_debug_borders = fail  # type: ignore[method-assign]
    app.debug_lines = fail  # type: ignore[method-assign]
    app._frame()

    assert app._debug_panel is None


def test_f1_alone_draws_no_borders():
    app = _PanelApp()
    app.window.fill((0, 0, 0))
    _press(app, pygame.K_F1)

    app._frame()

    assert app.window.get_at((100, 100)) == (0, 0, 0, 255)
    assert app.border_calls == 0
    assert app.draw_debug_calls == 1


def test_borders_are_drawn_under_the_panel_and_the_mouse():
    order = []
    app = _TrackedApp()
    _press(app, pygame.K_F1)
    _press(app, pygame.K_F2)
    app.draw = lambda: order.append("game")  # type: ignore[method-assign]
    app.draw_debug_borders = lambda: order.append("borders")  # type: ignore[method-assign]
    app.draw_debug = lambda: order.append("debug")  # type: ignore[method-assign]
    app.draw_mouse = lambda: order.append("mouse")  # type: ignore[method-assign]

    app._frame()

    assert order == ["game", "borders", "debug", "mouse"]


def test_the_panel_lists_window_panel_mouse_object_versions_and_game_lines():
    app = _PanelApp()
    app.mouse.position = (120, 110)
    _press(app, pygame.K_F1)

    app._frame()

    lines = app._debug_panel_lines(
        "menu",
        Debug.object_at(
            Debug.collect_objects(app.panel_manager.current_objects()), (120, 110)
        ),
    )
    assert lines[0].startswith("FPS limit: none, screen: ")
    assert lines[1].startswith("Window: fullscreen ")
    assert lines[2] == f"Canvas: {app.window.get_width()}x{app.window.get_height()}"
    assert lines[3:5] == ["Panel: menu", "Under mouse: play"]
    assert lines[5].startswith("Version: ") and "pygamine " in lines[5]
    assert lines[6:] == ["Enemies: 7"]


def test_the_panel_shows_the_fps_limit():
    app = _TrackedApp()
    app.set_fps_limit(144)

    assert app._debug_panel_lines("-", None)[0].startswith("FPS limit: 144, ")


def test_the_panel_says_the_browser_paces_the_frames_on_the_web(monkeypatch):
    app = _TrackedApp()
    monkeypatch.setattr(web, "is_web", lambda: True)
    monkeypatch.setattr(web, "is_fullscreen", lambda: False)

    assert app._debug_panel_lines("-", None)[0] == "FPS limit: browser, screen: ?"


def test_a_game_without_a_panel_manager_gets_the_panel_and_no_outlines():
    app = _TrackedApp()
    _press(app, pygame.K_F1)
    _press(app, pygame.K_F2)

    app._frame()

    assert app._debug_panel_lines("-", None)[3] == "Panel: -"
    assert app._debug_panel is not None


def test_the_version_line_survives_a_missing_pyproject(monkeypatch):
    app = _TrackedApp()

    def missing():
        raise RuntimeError("no pyproject")

    monkeypatch.setattr("pygamine.app.application.game_version", missing)

    assert "unknown, pygamine " in app._debug_panel_lines("-", None)[5]


def test_frame_records_the_work_time_without_the_wait_for_the_cap():
    app = _TrackedApp()
    app.set_fps_limit(50)  # 20 ms per frame, the work is far less
    for _ in range(4):
        app._frame()

    assert app.frame_stats.average_ms is not None
    assert app.frame_stats.work_average_ms is not None
    assert app.frame_stats.average_ms >= 15
    assert app.frame_stats.work_average_ms < app.frame_stats.average_ms / 2


def test_f11_calls_set_borderless_fullscreen_when_currently_fullscreen():
    """__init__ ends by calling set_fullscreen(), so _window_mode is already
    "fullscreen" at construction -- the first F11 press must advance to
    borderless, not straight back to windowed or re-enter set_fullscreen()
    (the original bug: checking `self.size == self.windowed_size`
    couldn't tell fullscreen from windowed, since both methods set the
    same `.size`)."""
    app = _TrackedApp()
    assert app._window_mode == "fullscreen"

    calls = []
    app.set_fullscreen = lambda: calls.append("set_fullscreen")
    app.set_borderless_fullscreen = lambda: calls.append("set_borderless_fullscreen")
    app.set_windowed = lambda: calls.append("set_windowed")

    app._handle_core_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F11))

    assert calls == ["set_borderless_fullscreen"]


def test_f11_calls_set_windowed_when_currently_borderless():
    app = _TrackedApp()
    app.set_borderless_fullscreen()
    assert app._window_mode == "borderless"

    calls = []
    app.set_fullscreen = lambda: calls.append("set_fullscreen")
    app.set_borderless_fullscreen = lambda: calls.append("set_borderless_fullscreen")
    app.set_windowed = lambda: calls.append("set_windowed")

    app._handle_core_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F11))

    assert calls == ["set_windowed"]


def test_f11_calls_set_fullscreen_when_currently_windowed():
    app = _TrackedApp()
    app.set_windowed()
    assert app._window_mode == "windowed"

    calls = []
    app.set_fullscreen = lambda: calls.append("set_fullscreen")
    app.set_borderless_fullscreen = lambda: calls.append("set_borderless_fullscreen")
    app.set_windowed = lambda: calls.append("set_windowed")

    app._handle_core_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F11))

    assert calls == ["set_fullscreen"]


def test_f11_cycles_through_all_three_modes_and_wraps_around():
    app = _TrackedApp()
    assert app._window_mode == "fullscreen"

    app._handle_core_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F11))
    assert app._window_mode == "borderless"

    app._handle_core_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F11))
    assert app._window_mode == "windowed"

    app._handle_core_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F11))
    assert app._window_mode == "fullscreen"


def test_set_borderless_fullscreen_sets_display_surface_to_fullscreen_size():
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(2000, 1500), fullscreen=(1024, 768))

    app.set_borderless_fullscreen()

    assert app.display_surface.get_size() == app.fullscreen_size
    assert app._window_mode == "borderless"
    assert app._is_fullscreen is False  # only exclusive FULLSCREEN counts as fullscreen


def test_set_borderless_fullscreen_keeps_mouse_scale_at_identity():
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(2000, 1500), fullscreen=(1024, 768))

    app.set_borderless_fullscreen()

    assert app.mouse.scale == (1.0, 1.0)


def test_escape_key_requests_exit(no_real_exit):
    app = _TrackedApp()
    app._handle_core_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))

    assert app._is_running is False
    assert no_real_exit["pygame_quit"] == 1
    assert no_real_exit["sys_exit"] == 1


def test_quit_event_requests_exit(no_real_exit):
    app = _TrackedApp()
    app._handle_core_event(pygame.event.Event(pygame.QUIT))

    assert app._is_running is False


def test_unrelated_key_event_does_not_toggle_debug_or_exit(no_real_exit):
    app = _TrackedApp()
    app._is_running = True

    app._handle_core_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_a))

    assert app._is_in_debug_mode is False
    assert app._is_running is True
    assert no_real_exit["sys_exit"] == 0


# ── event dispatch (_handle_events / handle_event) ─────────────────────


def test_handle_events_calls_handle_event_once_per_queued_event(monkeypatch):
    app = _TrackedApp()
    events = [
        pygame.event.Event(pygame.KEYDOWN, key=pygame.K_a),
        pygame.event.Event(pygame.KEYDOWN, key=pygame.K_b),
    ]
    monkeypatch.setattr(pygame.event, "get", lambda: events)

    app._handle_events()

    assert app.handled_events == events


# ── the press that skips the splash never reaches the game (#7) ──────────


def _key(event_type: int, key: int) -> pygame.event.Event:
    return pygame.event.Event(event_type, key=key)


def _button(event_type: int, button: int = 1) -> pygame.event.Event:
    return pygame.event.Event(event_type, button=button, pos=(0, 0))


@pytest.fixture
def splash_app(tmp_path):
    """A _TrackedApp with a one-image splash (long enough that only a skip
    ends it) and an empty event queue. splash_app.make_splash(...) builds
    another one like it."""
    from pygamine.app.splash_screen import ImageMedia, SplashScreen

    app = _TrackedApp()
    image_path = tmp_path / "splash.png"
    pygame.image.save(pygame.Surface((4, 4)), str(image_path))

    def make_splash(skip_completely: bool = True) -> SplashScreen:
        return SplashScreen(
            [ImageMedia(image_path, fade_in_ms=0, hold_ms=60_000)],
            skip_completely=skip_completely,
        )

    app.splash = make_splash()
    app.make_splash = make_splash
    pygame.event.clear()
    yield app
    pygame.event.clear()


def _types_and_codes(events) -> list[tuple[int, int]]:
    return [(e.type, getattr(e, "key", getattr(e, "button", 0))) for e in events]


@pytest.mark.parametrize("key", [pygame.K_SPACE, pygame.K_RETURN, pygame.K_ESCAPE])
def test_key_skipping_the_splash_never_reaches_the_game(splash_app, key):
    pygame.event.post(_key(pygame.KEYDOWN, key))
    splash_app.show_splash()
    assert splash_app.splash.is_done

    pygame.event.post(_key(pygame.KEYUP, key))  # released after the splash
    splash_app._handle_events()

    assert splash_app.handled_events == []


def test_release_before_the_splash_returns_never_reaches_the_game(splash_app):
    # Press and release in the same frame: the splash loop sees the release
    pygame.event.post(_key(pygame.KEYDOWN, pygame.K_SPACE))
    pygame.event.post(_key(pygame.KEYUP, pygame.K_SPACE))
    splash_app.show_splash()
    splash_app._handle_events()

    assert splash_app.handled_events == []


def test_mouse_click_skipping_the_splash_never_reaches_the_game(splash_app):
    pygame.event.post(_button(pygame.MOUSEBUTTONDOWN, 1))
    splash_app.show_splash()
    pygame.event.post(_button(pygame.MOUSEBUTTONUP, 1))
    splash_app._handle_events()

    assert splash_app.handled_events == []


def test_skipping_the_last_item_without_skip_completely(splash_app):
    # A plain skip of the last item ends the splash in that same frame
    splash_app.splash = splash_app.make_splash(skip_completely=False)
    pygame.event.post(_key(pygame.KEYDOWN, pygame.K_RETURN))
    splash_app.show_splash()
    assert splash_app.splash.is_done

    pygame.event.post(_key(pygame.KEYUP, pygame.K_RETURN))
    splash_app._handle_events()

    assert splash_app.handled_events == []


def test_holding_the_skip_key_across_the_splash_end_triggers_nothing(
    splash_app, no_real_exit
):
    pygame.event.post(_key(pygame.KEYDOWN, pygame.K_ESCAPE))
    splash_app.show_splash()

    # Key repeats while held, then the release, over several frames
    for _ in range(3):
        pygame.event.post(_key(pygame.KEYDOWN, pygame.K_ESCAPE))
        splash_app._handle_events()
    pygame.event.post(_key(pygame.KEYUP, pygame.K_ESCAPE))
    splash_app._handle_events()

    assert splash_app.handled_events == []
    assert no_real_exit["sys_exit"] == 0  # Escape's repeats didn't quit


def test_a_fresh_press_after_the_splash_is_delivered(splash_app):
    pygame.event.post(_key(pygame.KEYDOWN, pygame.K_SPACE))
    splash_app.show_splash()
    pygame.event.post(_key(pygame.KEYUP, pygame.K_SPACE))
    pygame.event.post(_key(pygame.KEYDOWN, pygame.K_SPACE))
    pygame.event.post(_key(pygame.KEYUP, pygame.K_SPACE))
    pygame.event.post(_button(pygame.MOUSEBUTTONDOWN, 1))
    pygame.event.post(_button(pygame.MOUSEBUTTONUP, 1))
    splash_app._handle_events()

    assert _types_and_codes(splash_app.handled_events) == [
        (pygame.KEYDOWN, pygame.K_SPACE),
        (pygame.KEYUP, pygame.K_SPACE),
        (pygame.MOUSEBUTTONDOWN, 1),
        (pygame.MOUSEBUTTONUP, 1),
    ]


def test_other_input_after_the_splash_is_untouched(splash_app):
    pygame.event.post(_key(pygame.KEYDOWN, pygame.K_SPACE))
    splash_app.show_splash()
    pygame.event.post(_key(pygame.KEYUP, pygame.K_a))
    pygame.event.post(_key(pygame.KEYUP, pygame.K_RETURN))
    pygame.event.post(_button(pygame.MOUSEBUTTONUP, 1))
    splash_app._handle_events()

    assert _types_and_codes(splash_app.handled_events) == [
        (pygame.KEYUP, pygame.K_a),
        (pygame.KEYUP, pygame.K_RETURN),
        (pygame.MOUSEBUTTONUP, 1),
    ]


def test_events_reach_the_game_without_a_splash():
    app = _TrackedApp()
    assert app.splash is None
    pygame.event.clear()
    pygame.event.post(_key(pygame.KEYUP, pygame.K_SPACE))
    app._handle_events()

    assert _types_and_codes(app.handled_events) == [(pygame.KEYUP, pygame.K_SPACE)]


def test_base_handle_event_update_draw_are_harmless_no_ops():
    app = Application(size=(320, 240), title="Base", fps=0)
    app.handle_event(pygame.event.Event(pygame.USEREVENT))
    app.update()
    app.draw()  # none of these should raise


# ── draw_mouse ────────────────────────────────────────────────────────


def test_draw_mouse_calls_mouse_draw_with_window():
    calls = []
    app = _TrackedApp()
    app.mouse.draw = lambda window: calls.append(window)

    app.draw_mouse()

    assert calls == [app.window]


def test_draw_mouse_skips_when_mouse_is_falsy():
    app = _TrackedApp(mouse=None)
    app.draw_mouse()  # must not raise with no mouse object


# ── _present ──────────────────────────────────────────────────────────


def test_present_blits_directly_regardless_of_the_windowed_size_chosen():
    """self.window is always rebuilt to match display_surface exactly, so
    _present() never needs to scale -- even a windowed size much smaller
    than the preferred size (previously the "different sizes" case) still
    blits 1:1."""
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(2000, 1500), fullscreen=(1024, 768))
    app.set_windowed()
    assert app.window.get_size() == app.display_surface.get_size()
    app.window.fill((10, 20, 30))

    app._present()

    assert app.display_surface.get_at((0, 0))[:3] == (10, 20, 30)


# ── render_scale ─────────────────────────────────────────────────────────


def test_render_scale_defaults_to_1_and_window_matches_display():
    app = _TrackedApp()
    assert app.render_scale == 1.0
    assert app.window.get_size() == app.display_surface.get_size()


def test_render_scale_below_1_shrinks_the_logical_window_relative_to_display():
    app = _TrackedApp(render_scale=0.5)
    _pin_dimensions(app, windowed=(2000, 1500), fullscreen=(1024, 768))
    app.set_fullscreen()

    assert app.window.get_size() == (512, 384)  # round(1024*0.5), round(768*0.5)
    assert app.display_surface.get_size() == (1024, 768)  # display itself is untouched


def test_render_scale_applies_across_every_window_mode():
    app = _TrackedApp(render_scale=0.5)
    _pin_dimensions(app, windowed=(2000, 1500), fullscreen=(1024, 768))

    app.set_windowed()
    physical = app.display_surface.get_size()
    assert app.window.get_size() == (round(physical[0] * 0.5), round(physical[1] * 0.5))

    app.set_borderless_fullscreen()
    assert app.window.get_size() == (512, 384)


def test_present_upscales_when_render_scale_is_below_1():
    app = _TrackedApp(render_scale=0.5)
    _pin_dimensions(app, windowed=(2000, 1500), fullscreen=(1024, 768))
    app.set_fullscreen()
    assert app.window.get_size() != app.display_surface.get_size()
    app.window.fill((10, 20, 30))

    app._present()  # must not raise scaling a smaller surface onto a larger one

    assert app.display_surface.get_at((0, 0))[:3] == (10, 20, 30)


def test_set_render_scale_rebuilds_the_window_and_fires_on_canvas_resized():
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(2000, 1500), fullscreen=(1024, 768))
    app.set_fullscreen()
    calls = []
    app.on_canvas_resized = lambda size: calls.append(size)

    app.set_render_scale(0.5)

    assert app.window.get_size() == (512, 384)
    assert calls == [(512, 384)]


def test_set_render_scale_to_the_same_value_is_a_noop():
    app = _TrackedApp(render_scale=0.5)
    _pin_dimensions(app, windowed=(2000, 1500), fullscreen=(1024, 768))
    app.set_fullscreen()
    window_before = app.window
    calls = []
    app.on_canvas_resized = lambda size: calls.append(size)

    app.set_render_scale(0.5)

    assert calls == []
    assert app.window is window_before


def test_set_render_scale_updates_mouse_scale():
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(2000, 1500), fullscreen=(1024, 768))
    app.set_fullscreen()
    assert app.mouse.scale == (1.0, 1.0)

    app.set_render_scale(0.5)

    assert app.mouse.scale == (0.5, 0.5)


# ── _rebuild_window_surface / on_canvas_resized ─────────────────────────


def test_window_matches_display_surface_after_every_mode_switch():
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(2000, 1500), fullscreen=(1024, 768))

    for switch in (
        app.set_windowed,
        app.set_fullscreen,
        app.set_borderless_fullscreen,
        app.set_windowed,
    ):
        switch()
        assert app.window.get_size() == app.display_surface.get_size()


def test_on_canvas_resized_fires_with_the_new_size_when_it_actually_changes():
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(2000, 1500), fullscreen=(1024, 768))
    calls = []
    app.on_canvas_resized = lambda size: calls.append(size)

    app.set_windowed()  # 1024x768 -> windowed size, a real change

    assert calls == [app.display.windowed_physical_size()]


def test_on_canvas_resized_does_not_fire_when_the_size_is_unchanged():
    """set_fullscreen() and set_borderless_fullscreen() both target
    fullscreen_size -- toggling between them shouldn't fire a resize hook
    or recreate the surface (avoids a spurious camera/UI re-layout and a
    one-frame black flash)."""
    app = _TrackedApp()
    _pin_dimensions(app, windowed=(2000, 1500), fullscreen=(1024, 768))
    app.set_fullscreen()
    window_before = app.window
    calls = []
    app.on_canvas_resized = lambda size: calls.append(size)

    app.set_borderless_fullscreen()

    assert calls == []
    assert app.window is window_before


# ── run() loop ──────────────────────────────────────────────────────────


def test_run_calls_update_and_draw_each_frame_until_stopped(monkeypatch):
    monkeypatch.setattr(pygame.event, "get", lambda: [])

    app = _TrackedApp()

    def _stop_after_first_frame():
        app.update_calls += 1
        if app.update_calls >= 3:
            app._is_running = False

    app.update = _stop_after_first_frame
    app.run()

    assert app.update_calls == 3
    assert app.draw_calls == 3


def test_run_calls_draw_debug_only_in_debug_mode(monkeypatch):
    monkeypatch.setattr(pygame.event, "get", lambda: [])
    app = _TrackedApp()
    app._is_in_debug_mode = True

    call_count = {"n": 0}

    def _stop_after_one():
        call_count["n"] += 1
        if call_count["n"] >= 1:
            app._is_running = False

    app.update = _stop_after_one
    app.run()

    assert app.draw_debug_calls == 1


def test_run_does_not_call_draw_debug_when_disabled(monkeypatch):
    monkeypatch.setattr(pygame.event, "get", lambda: [])
    app = _TrackedApp()
    assert app._is_in_debug_mode is False

    def _stop():
        app._is_running = False

    app.update = _stop
    app.run()

    assert app.draw_debug_calls == 0


def test_run_stops_via_a_queued_quit_event(monkeypatch, no_real_exit):
    """The realistic path: run() processes a real QUIT event through
    _handle_events -> _handle_core_event -> on_exit_request -> exit(),
    which flips _is_running so the loop doesn't continue to a next frame."""
    app = _TrackedApp()
    monkeypatch.setattr(pygame.event, "get", lambda: [pygame.event.Event(pygame.QUIT)])

    app.run()

    assert app._is_running is False
    assert app.update_calls == 1  # completed the frame it was asked to exit on
    assert no_real_exit["sys_exit"] == 1


# ── splash (show_splash / run() integration) ──────────────────────────────
#
# Every project that sets self.splash used to override run() itself to call
# splash.run(...) before super().run() -- five copies of the identical
# comment explaining why (bypassing _present()'s scale step). Moved into
# Application itself: run() always calls show_splash() first, which is a
# no-op while self.splash stays None (the default set in __init__).


class _FakeSplash:
    def __init__(self):
        self.calls = []

    def run(self, surface, clock, fps):
        self.calls.append((surface, clock, fps))


def test_splash_defaults_to_none():
    app = _TrackedApp()
    assert app.splash is None


def test_show_splash_is_a_noop_when_none_is_set():
    app = _TrackedApp()
    app.show_splash()  # must not raise


def test_show_splash_delegates_to_the_splash_screen_with_the_real_display_surface():
    app = _TrackedApp()
    fake = _FakeSplash()
    app.splash = fake

    app.show_splash()

    assert fake.calls == [(app.display_surface, app.clock, app._fps)]


def test_run_shows_the_splash_exactly_once_before_the_main_loop(monkeypatch):
    monkeypatch.setattr(pygame.event, "get", lambda: [])
    app = _TrackedApp()
    fake = _FakeSplash()
    app.splash = fake

    def _stop():
        app.update_calls += 1
        app._is_running = False

    app.update = _stop
    app.run()

    assert len(fake.calls) == 1
    assert app.update_calls == 1  # loop still ran normally afterward


def test_run_skips_splash_entirely_when_none_is_set(monkeypatch):
    monkeypatch.setattr(pygame.event, "get", lambda: [])
    app = _TrackedApp()
    assert app.splash is None

    def _stop():
        app.update_calls += 1
        app._is_running = False

    app.update = _stop
    app.run()  # must not raise despite no splash ever being set

    assert app.update_calls == 1


# ── exit() ──────────────────────────────────────────────────────────────


def test_exit_stops_the_loop_flag_and_calls_quit_and_sys_exit(no_real_exit):
    app = _TrackedApp()
    app._is_running = True

    app.exit()

    assert app._is_running is False
    assert no_real_exit["pygame_quit"] == 1
    assert no_real_exit["sys_exit"] == 1


def test_on_exit_request_delegates_to_exit(no_real_exit):
    app = _TrackedApp()
    calls = []
    app.exit = lambda: calls.append(1)

    app.on_exit_request()

    assert calls == [1]


def test_init_builds_the_real_canvas_once_and_fires_on_canvas_resized_once():
    """__init__ starts self.window as an empty placeholder; the first
    set_fullscreen() must still replace it with the real, display-sized
    canvas and fire on_canvas_resized() exactly once, as before #14."""
    calls: list[tuple[int, int]] = []

    class _ResizeApp(_TrackedApp):
        def on_canvas_resized(self, new_size):
            calls.append(new_size)

    app = _ResizeApp()
    assert app.window.get_size() == app.fullscreen_size
    assert app.window.get_size() != (0, 0)
    assert calls == [app.fullscreen_size]


# ── Display delegation ───────────────────────────────────────────────────


def test_display_attributes_forward_to_display_both_ways():
    app = _TrackedApp()
    assert app.display_surface is app.display.display_surface
    assert app.window is app.display.window
    assert app.mouse is app.display.mouse

    app.render_scale = 0.5
    assert app.display.render_scale == 0.5
    app.fixed_aspect = True
    assert app.display.fixed_aspect is True
    app.windowed_size = (10, 20)
    assert app.display.windowed_size == (10, 20)
    replacement = Mouse()
    app.mouse = replacement
    assert app.display.mouse is replacement


def test_canvas_resize_sets_size_before_calling_subclass_hook():
    seen = []

    class _Hook(_TrackedApp):
        def on_canvas_resized(self, new_size):
            seen.append((new_size, self.size, self.window.get_size()))

    app = _Hook()
    assert seen == [(app.size, app.size, app.size)]
    seen.clear()
    app.set_render_scale(0.5)
    assert len(seen) == 1
    new_size, size_in_hook, window_in_hook = seen[0]
    assert new_size == size_in_hook == window_in_hook == app.size


def test_subclass_setter_override_is_used_by_set_window_mode():
    calls = []

    class _Custom(_TrackedApp):
        def set_borderless_fullscreen(self):
            calls.append("borderless")
            super().set_borderless_fullscreen()

    app = _Custom()
    app.set_window_mode("borderless")
    app.cycle_window_mode()
    assert calls == ["borderless"]
    assert app.window_mode == "windowed"


def test_subclass_set_windowed_override_runs_from_set_resolution():
    calls = []

    class _Custom(_TrackedApp):
        def set_windowed(self):
            calls.append("windowed")
            super().set_windowed()

    app = _Custom()
    app.set_windowed()
    calls.clear()
    app.set_resolution((1024, 576))
    assert calls == ["windowed"]


def test_subclass_set_fullscreen_override_runs_from_reset_window_settings():
    calls = []

    class _Custom(_TrackedApp):
        def set_fullscreen(self):
            calls.append("fullscreen")
            super().set_fullscreen()

    app = _Custom()
    calls.clear()
    app.reset_window_settings()
    assert calls == ["fullscreen"]


def test_subclass_set_resolution_override_runs_from_cycle_and_restore():
    picks = []

    class _Custom(_TrackedApp):
        def set_resolution(self, size):
            picks.append(size)
            super().set_resolution(size)

    app = _Custom()
    cycled = app.cycle_resolution()
    app.restore_window_settings({"window_size": [800, 600]})
    assert picks == [cycled, (800, 600)]


def test_subclass_set_window_mode_override_runs_from_cycle_and_restore():
    modes = []

    class _Custom(_TrackedApp):
        def set_window_mode(self, mode):
            modes.append(mode)
            super().set_window_mode(mode)

    app = _Custom()
    app.cycle_window_mode()
    app.restore_window_settings({"window_mode": "windowed"})
    assert modes == ["borderless", "windowed"]


# ── run / run_async ────────────────────────────────────────────────────────


class _StoppingApp(_TrackedApp):
    """Records the order of the per-frame hooks and stops after `frames`."""

    def __init__(self, frames: int):
        super().__init__()
        self.frames = frames
        self.calls: list[str] = []

    def _listen_inputs(self):
        self.calls.append("inputs")

    def _handle_events(self):
        self.calls.append("events")

    def update(self):
        self.calls.append("update")
        if self.update_calls + 1 >= self.frames:
            self._is_running = False
        super().update()

    def draw(self):
        self.calls.append("draw")

    def _present(self):
        self.calls.append("present")


def test_run_async_runs_the_same_frames_as_run():
    import asyncio

    sync_app = _StoppingApp(frames=3)
    async_app = _StoppingApp(frames=3)

    sync_app.run()
    asyncio.run(async_app.run_async())

    assert async_app.calls == sync_app.calls
    assert async_app.update_calls == sync_app.update_calls == 3
    assert sync_app.calls[:5] == ["inputs", "events", "update", "draw", "present"]


def test_run_async_yields_to_the_event_loop_every_frame():
    import asyncio

    app = _StoppingApp(frames=4)
    seen_by_other_task: list[int] = []

    async def other() -> None:
        # Only gets to run if run_async awaits between frames.
        while app._is_running:
            seen_by_other_task.append(app.update_calls)
            await asyncio.sleep(0)

    async def main() -> None:
        await asyncio.gather(app.run_async(), other())

    asyncio.run(main())

    assert app.update_calls == 4
    # The other task ran between frames, so it saw every intermediate count.
    assert {1, 2, 3} <= set(seen_by_other_task)
    assert seen_by_other_task == sorted(seen_by_other_task)


def test_run_async_shows_the_splash_first():
    import asyncio

    app = _StoppingApp(frames=1)
    order: list[str] = []
    app.show_splash = lambda: order.append("splash")  # type: ignore[method-assign]

    asyncio.run(app.run_async())

    assert order == ["splash"]
    assert app.calls[-1] == "present"


# ── web build: F11 asks the browser for fullscreen ─────────────────────────


F11 = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F11)


def test_f11_on_the_web_reports_the_requested_mode_at_once_and_the_real_one_after(
    browser,
):
    app = _TrackedApp()
    # The browser's state, not the Display's (which starts as "fullscreen").
    assert not app._is_fullscreen
    assert app.window_mode == app._window_mode == "windowed"
    app._handle_core_event(F11)
    assert browser.fullscreen_requests == [True]
    assert browser.document.fullscreenElement is None  # the browser is slow
    assert app._is_fullscreen  # but the requested mode is already reported
    assert app.window_mode == app._window_mode == "fullscreen"
    browser.settle()
    app._frame()
    assert app._is_fullscreen and app.window_mode == "fullscreen"
    app._handle_core_event(F11)
    assert app.window_mode == "windowed"
    browser.settle()
    app._frame()
    assert browser.fullscreen_requests == [True, False]
    assert app.window_mode == "windowed"


def test_a_second_f11_while_the_first_is_pending_sends_no_second_request(browser):
    app = _TrackedApp()
    app._handle_core_event(F11)
    app._handle_core_event(F11)
    assert browser.fullscreen_requests == [True]
    assert app.window_mode == "fullscreen"


def test_a_refused_fullscreen_request_leaves_the_mode_and_allows_another_try(browser):
    app = _TrackedApp()
    app._handle_core_event(F11)
    browser.reject()
    app._frame()
    assert app.window_mode == "windowed" and not app._is_fullscreen
    assert app.mode_label.opacity() == 0  # nothing happened, nothing is shown
    app._handle_core_event(F11)
    assert browser.fullscreen_requests == [True, True]


def test_cycle_window_mode_on_desktop_never_touches_the_page(monkeypatch):
    window = FakeWindow()
    monkeypatch.setattr(platform, "window", window, raising=False)  # desktop platform
    app = _TrackedApp()
    calls = []
    monkeypatch.setattr(app.display, "cycle_window_mode", calls.append)
    app.cycle_window_mode(2)
    assert calls == [2]
    assert window.fullscreen_requests == [] and window.evals == []
    assert window.document.enter_calls == window.document.exit_calls == 0


@pytest.fixture
def ticks(monkeypatch):
    now = {"ms": 5000}
    monkeypatch.setattr(pygame.time, "get_ticks", lambda: now["ms"])
    return now


def test_the_web_page_script_is_installed_at_startup_not_on_the_first_f11(browser):
    _TrackedApp()
    assert any("pygamineFullscreen" in script for script in browser.evals)
    assert browser.fullscreen_requests == []  # startup asks the browser for nothing


def test_a_stale_refusal_does_not_cancel_a_later_f11(browser):
    app = _TrackedApp()
    web.set_fullscreen(True)  # a game's own button, refused
    browser.reject()
    app._handle_core_event(F11)
    browser.settle()
    app._frame()
    assert app.window_mode == "fullscreen"
    assert app.mode_label.text == "Fullscreen" and app.mode_label.opacity() == 255


def test_a_request_never_sticks_when_the_browser_leaves_fullscreen_again(browser):
    app = _TrackedApp()
    app._handle_core_event(F11)
    browser.settle()
    browser.leave_fullscreen()  # a tab switch before the game ran a frame
    app._frame()
    assert app.window_mode == "windowed"
    assert app.mode_label.opacity() == 0  # the browser is not in the new mode
    app._handle_core_event(F11)
    assert browser.fullscreen_requests == [True, True]  # F11 works again


def test_a_request_the_browser_never_answers_times_out(browser, ticks):
    app = _TrackedApp()
    app._handle_core_event(F11)
    ticks["ms"] += 1999
    app._frame()
    assert app.window_mode == "fullscreen"  # still pending
    ticks["ms"] += 1
    app._frame()
    assert app.window_mode == "windowed"  # the browser's real state again
    app._handle_core_event(F11)
    assert browser.fullscreen_requests == [True, True]


def test_the_web_label_is_for_f11_not_for_other_requests(browser):
    app = _TrackedApp()
    app.cycle_window_mode()  # a settings row
    browser.settle()
    app._frame()
    assert app.window_mode == "fullscreen"
    assert app.mode_label.opacity() == 0
    app._handle_core_event(F11)  # now F11
    browser.settle()
    app._frame()
    assert app.mode_label.text == "Windowed" and app.mode_label.opacity() == 255


def test_a_second_f11_during_a_settings_request_shows_no_label(browser):
    app = _TrackedApp()
    app.cycle_window_mode()
    app._handle_core_event(F11)  # ignored: one request at a time
    browser.settle()
    app._frame()
    assert browser.fullscreen_requests == [True]
    assert app.mode_label.opacity() == 0


def test_set_window_mode_on_the_web_uses_the_same_request_path(browser):
    app = _TrackedApp()
    app.set_window_mode("fullscreen")
    assert app.window_mode == "fullscreen" and browser.fullscreen_requests == [True]
    browser.settle()
    app._frame()
    app.set_windowed()
    assert app.window_mode == "windowed" and browser.fullscreen_requests == [
        True,
        False,
    ]
    browser.settle()
    app._frame()
    app.set_fullscreen()
    assert browser.fullscreen_requests == [True, False, True]


def test_borderless_is_not_available_on_the_web(browser):
    app = _TrackedApp()
    with pytest.raises(ValueError, match="browser"):
        app.set_window_mode("borderless")
    with pytest.raises(ValueError, match="browser"):
        app.set_borderless_fullscreen()
    with pytest.raises(ValueError, match="browser"):
        app.set_window_mode("bogus")
    assert browser.fullscreen_requests == []


def test_restore_and_reset_window_settings_do_nothing_on_the_web(browser):
    app = _TrackedApp()
    app.restore_window_settings(
        {"window_mode": "fullscreen", "window_size": [800, 600]}
    )
    app.reset_window_settings()
    assert browser.fullscreen_requests == []
    assert app.window_settings()["window_mode"] == "windowed"


def test_a_subclass_can_read_window_mode_while_the_app_is_being_built(browser):
    seen = []

    class Reader(_TrackedApp):
        def on_canvas_resized(self, new_size):
            seen.append((self.window_mode, self._is_fullscreen))

    Reader()
    assert seen  # the first set_fullscreen() ran the hook without an error


def test_f11_names_no_mode_on_desktop_when_the_override_changed_nothing():
    class Stuck(_TrackedApp):
        def cycle_window_mode(self, step=1):
            pass  # an override that skips super()

    app = Stuck()
    app._handle_core_event(F11)
    assert app.mode_label.opacity() == 0


# ── window icon ────────────────────────────────────────────────────────────


@pytest.fixture
def icon_calls(monkeypatch) -> list[str]:
    """Order of the DPI call, set_icon and the first set_mode()."""
    calls: list[str] = []
    real_set_mode = pygame.display.set_mode

    def set_mode(*args, **kwargs):
        calls.append("set_mode")
        return real_set_mode(*args, **kwargs)

    monkeypatch.setattr(
        Application, "_set_windows_dpi_aware", staticmethod(lambda: calls.append("dpi"))
    )
    monkeypatch.setattr(pygame.display, "set_icon", lambda icon: calls.append("icon"))
    monkeypatch.setattr(pygame.display, "set_mode", set_mode)
    return calls


def _write_icon(path):
    pygame.image.save(pygame.Surface((8, 8)), path)
    return path


def test_window_icon_is_set_after_the_dpi_call_and_before_the_first_set_mode(
    icon_calls, tmp_path
):
    _TrackedApp(window_icon=_write_icon(tmp_path / "icon.png"))

    assert icon_calls[:3] == ["dpi", "icon", "set_mode"]
    assert icon_calls.count("icon") == 1


def test_window_icon_passes_the_loaded_image_to_set_icon(monkeypatch, tmp_path):
    icons: list[pygame.Surface] = []
    monkeypatch.setattr(pygame.display, "set_icon", icons.append)

    _TrackedApp(window_icon=_write_icon(tmp_path / "icon.png"))

    assert len(icons) == 1
    assert icons[0].get_size() == (8, 8)


def test_window_icon_accepts_a_str_path(monkeypatch, tmp_path):
    icons: list[pygame.Surface] = []
    monkeypatch.setattr(pygame.display, "set_icon", icons.append)

    _TrackedApp(window_icon=str(_write_icon(tmp_path / "icon.png")))

    assert len(icons) == 1


def test_no_window_icon_never_calls_set_icon(icon_calls):
    _TrackedApp()

    assert "icon" not in icon_calls


def test_missing_window_icon_file_warns_and_still_starts(icon_calls, tmp_path, caplog):
    with caplog.at_level("WARNING", logger="pygamine.app.application"):
        app = _TrackedApp(window_icon=tmp_path / "missing.png")

    assert "icon" not in icon_calls
    assert "missing.png" in caplog.text
    assert app.window is not None


def test_corrupt_window_icon_file_warns_and_still_starts(icon_calls, tmp_path, caplog):
    broken = tmp_path / "broken.png"
    broken.write_bytes(b"not an image")

    with caplog.at_level("WARNING", logger="pygamine.app.application"):
        app = _TrackedApp(window_icon=broken)

    assert "icon" not in icon_calls
    assert "broken.png" in caplog.text
    assert app.window is not None


def test_window_icon_is_skipped_on_the_web(browser, monkeypatch, tmp_path):
    calls: list[str] = []
    monkeypatch.setattr(pygame.display, "set_icon", lambda icon: calls.append("icon"))

    _TrackedApp(window_icon=_write_icon(tmp_path / "icon.png"))

    assert calls == []
