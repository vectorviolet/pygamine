"""FramePacer, the frame cap validation, and the Application frame-rate API.
Pacing runs on a fake clock, so nothing here depends on real time."""

from __future__ import annotations

import pygame
import pytest

from pygamine import web
from pygamine.app.application import Application
from pygamine.app.display import Display
from pygamine.app.pacing import FramePacer, validate_fps_limit


class _FakeTime:
    """A clock that moves 10 microseconds on each read, plus a sleep that
    moves it by exactly the requested time (a real sleep may run late)."""

    def __init__(self, oversleep: float = 0.0) -> None:
        self.now = 100.0
        self.oversleep = oversleep
        self.sleeps: list[float] = []

    def clock(self) -> float:
        self.now += 0.00001
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds + self.oversleep


def _pacer(fake: _FakeTime) -> FramePacer:
    return FramePacer(clock=fake.clock, sleep=fake.sleep)


# ── validation ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("value", [1, 60, 165, None])
def test_validate_fps_limit_accepts_positive_ints_and_none(value):
    assert validate_fps_limit(value) == value


@pytest.mark.parametrize("value", [0, -1, -60])
def test_validate_fps_limit_rejects_zero_and_negative(value):
    with pytest.raises(ValueError, match="positive"):
        validate_fps_limit(value)


@pytest.mark.parametrize("value", [60.0, "60", True])
def test_validate_fps_limit_rejects_non_ints(value):
    with pytest.raises(TypeError):
        validate_fps_limit(value)  # type: ignore[arg-type]


# ── FramePacer ─────────────────────────────────────────────────────────────


def test_pacer_frames_start_one_period_apart():
    fake = _FakeTime()
    pacer = _pacer(fake)
    pacer.tick(100)
    start = fake.now
    for _ in range(50):
        pacer.tick(100)
    # 50 periods of 10 ms, to within the spin step of the fake clock
    assert fake.now - start == pytest.approx(0.5, abs=0.001)


def test_pacer_keeps_a_fractional_period():
    """165 fps is 6.06 ms; whole-millisecond clocks can only do 6 or 7."""
    fake = _FakeTime()
    pacer = _pacer(fake)
    pacer.tick(165)
    start = fake.now
    for _ in range(165):
        pacer.tick(165)
    assert fake.now - start == pytest.approx(1.0, abs=0.001)


def test_pacer_sleeps_only_most_of_the_wait_and_spins_the_rest():
    fake = _FakeTime()
    pacer = _pacer(fake)
    pacer.tick(60)
    pacer.tick(60)
    assert fake.sleeps
    assert max(fake.sleeps) < 1 / 60 - FramePacer.SPIN_MARGIN + 0.0001


def test_pacer_short_wait_only_spins():
    fake = _FakeTime()
    pacer = _pacer(fake)
    pacer.tick(1000)  # 1 ms period is shorter than the spin margin
    pacer.tick(1000)
    assert fake.sleeps == []


def test_pacer_does_not_run_a_burst_after_a_slow_frame():
    fake = _FakeTime()
    pacer = _pacer(fake)
    pacer.tick(100)
    fake.now += 0.5  # a half second hitch
    before = fake.now
    pacer.tick(100)  # the frame already took longer than a period: no wait
    assert fake.now - before < 0.001
    before = fake.now
    pacer.tick(100)  # and the next frame is paced normally, not rushed
    assert fake.now - before == pytest.approx(0.01, abs=0.001)


def test_pacer_without_a_cap_never_waits():
    fake = _FakeTime()
    pacer = _pacer(fake)
    for _ in range(5):
        pacer.tick(0)
    assert fake.sleeps == []
    assert fake.now == 100.0  # the clock was not even read


def test_pacer_starts_a_new_schedule_when_the_cap_changes():
    fake = _FakeTime()
    pacer = _pacer(fake)
    pacer.tick(10)
    pacer.tick(10)
    before = fake.now
    pacer.tick(50)  # new cap: one 20 ms period from now, not from the old deadline
    assert fake.now - before == pytest.approx(0.02, abs=0.001)


# ── Application ────────────────────────────────────────────────────────────


class _App(Application):
    def __init__(self, fps: int = 60) -> None:
        super().__init__(size=(320, 240), title="Test", fps=fps)


def test_fps_limit_starts_at_the_constructor_value():
    assert _App(fps=165).fps_limit == 165


def test_constructor_zero_means_no_cap():
    assert _App(fps=0).fps_limit is None


def test_set_fps_limit_changes_the_cap_and_none_removes_it():
    app = _App()
    app.set_fps_limit(144)
    assert app.fps_limit == 144
    assert app._fps == 144
    app.set_fps_limit(None)
    assert app.fps_limit is None
    assert app._fps == 0


@pytest.mark.parametrize("value", [0, -5])
def test_set_fps_limit_rejects_zero_and_negative_and_keeps_the_old_cap(value):
    app = _App(fps=60)
    with pytest.raises(ValueError):
        app.set_fps_limit(value)
    assert app.fps_limit == 60


def test_set_fps_limit_rejects_a_float():
    app = _App(fps=60)
    with pytest.raises(TypeError):
        app.set_fps_limit(59.9)  # type: ignore[arg-type]
    assert app.fps_limit == 60


def test_frame_uses_the_pacer_with_the_current_cap(monkeypatch):
    app = _App(fps=60)
    caps: list[int] = []
    monkeypatch.setattr(app._pacer, "tick", caps.append)
    app._frame()
    app.set_fps_limit(None)
    app._frame()
    app.set_fps_limit(30)
    app._frame()
    assert caps == [60, 0, 30]


def test_frame_records_the_frame_on_the_pygame_clock_without_a_cap():
    """Games read clock.get_time(): each frame must still call clock.tick(),
    with no cap (the pacer does the waiting)."""
    app = _App(fps=60)
    ticks: list[tuple] = []
    real = app.clock

    class _Spy:
        def tick(self, *args):
            ticks.append(args)
            return real.tick(*args)

    app.clock = _Spy()  # type: ignore[assignment]
    app._pacer.tick = lambda fps: None  # type: ignore[method-assign]
    app._frame()
    app._frame()
    assert ticks == [(), ()]


def test_fps_can_be_read_while_the_application_is_being_built():
    seen: list[object] = []

    class _Early(Application):
        def on_canvas_resized(self, new_size):
            seen.append(self.fps)  # the first call comes from the constructor
            seen.append(self.clock)

    _Early(size=(320, 240), title="Early", fps=60)
    assert seen[0] is None
    assert isinstance(seen[1], pygame.time.Clock)


@pytest.mark.parametrize("fps", [-1, 59.94, True])
def test_constructor_rejects_a_cap_the_setter_would_reject(fps):
    with pytest.raises((ValueError, TypeError)):
        Application(size=(320, 240), title="Bad", fps=fps)


def test_fps_is_the_frame_stats_value_and_works_outside_debug_mode():
    app = _App(fps=0)
    assert app.fps is None  # nothing measured yet
    assert app._is_in_debug_mode is False
    app._frame()
    app._frame()
    app._frame()
    assert app.fps is not None
    assert app.fps == app.frame_stats.fps


# ── refresh rate ───────────────────────────────────────────────────────────


def test_refresh_rate_reads_the_current_display(monkeypatch):
    app = _App()
    monkeypatch.setattr(pygame.display, "get_current_refresh_rate", lambda: 144)
    assert app.refresh_rate() == 144


def test_refresh_rate_is_read_again_after_a_window_mode_change(monkeypatch):
    app = _App()
    rates = {"windowed": 60, "borderless": 165}
    monkeypatch.setattr(
        pygame.display,
        "get_current_refresh_rate",
        lambda: rates[app.window_mode],
    )
    app.set_windowed()
    assert app.refresh_rate() == 60
    app.set_borderless_fullscreen()
    assert app.refresh_rate() == 165


def test_refresh_rate_is_none_when_the_system_reports_zero(monkeypatch):
    app = _App()
    monkeypatch.setattr(pygame.display, "get_current_refresh_rate", lambda: 0)
    assert app.refresh_rate() is None


def test_refresh_rate_is_none_without_a_window(monkeypatch):
    def no_window() -> int:
        raise pygame.error("No open window")

    monkeypatch.setattr(pygame.display, "get_current_refresh_rate", no_window)
    assert Display.refresh_rate() is None


def test_refresh_rate_is_none_when_the_display_is_not_initialized(monkeypatch):
    monkeypatch.setattr(pygame.display, "get_init", lambda: False)
    assert Display.refresh_rate() is None


# ── VSync ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("enabled", [True, False])
def test_set_vsync_reports_that_vsync_is_not_active(enabled):
    assert _App().set_vsync(enabled) is False


def test_set_vsync_leaves_the_display_and_cap_untouched():
    app = _App(fps=120)
    surface = app.display_surface
    mode = app.window_mode
    app.set_vsync(True)
    assert app.display_surface is surface
    assert app.window_mode == mode
    assert app.fps_limit == 120


# ── web ────────────────────────────────────────────────────────────────────


def _web_app(monkeypatch, fps: int = 60) -> Application:
    """An Application built on desktop, then switched to the web code paths
    (building one for real needs the browser's `window`)."""
    app = _App(fps=fps)
    monkeypatch.setattr(web, "is_web", lambda: True)
    return app


def test_web_set_fps_limit_does_not_raise_and_changes_nothing(monkeypatch):
    app = _web_app(monkeypatch)
    app.set_fps_limit(30)
    app.set_fps_limit(None)
    assert app.fps_limit == 60


def test_web_set_fps_limit_still_rejects_bad_values(monkeypatch):
    with pytest.raises(ValueError):
        _web_app(monkeypatch).set_fps_limit(0)


def test_web_refresh_rate_and_vsync(monkeypatch):
    app = _web_app(monkeypatch)
    assert app.refresh_rate() is None
    assert app.set_vsync(True) is False


def test_web_frame_keeps_the_old_clock_tick_and_skips_the_pacer(monkeypatch):
    app = _web_app(monkeypatch)
    paced: list[int] = []
    monkeypatch.setattr(app._pacer, "tick", paced.append)
    ticks: list[int] = []

    class _Clock:
        def tick(self, fps: int = 0) -> int:
            ticks.append(fps)
            return 0

    app.clock = _Clock()  # type: ignore[assignment]
    app._wait_for_next_frame()
    assert ticks == [60]
    assert paced == []
