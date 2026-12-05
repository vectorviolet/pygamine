"""Unit tests for Debug: the F1 debug-overlay renderer (background panel,
border, and per-source key/value text lines).
"""

from __future__ import annotations

import pygame
import pytest

from pygamine.app.debug import Debug, FrameStats


@pytest.fixture
def font() -> pygame.font.Font:
    return pygame.font.Font(None, 16)


# ── get_debug_lines ─────────────────────────────────────────────────────


def test_get_debug_lines_with_no_sources_yields_only_the_header():
    lines = list(Debug.get_debug_lines([]))
    assert lines == ["DEBUG MODE", "==============================="]


def test_get_debug_lines_yields_source_and_key_value_lines():
    lines = list(Debug.get_debug_lines([("Player", {"hp": 10, "x": 5})]))
    assert lines == [
        "DEBUG MODE",
        "===============================",
        "Player",
        "hp: 10",
        "x: 5",
        "",
    ]


def test_get_debug_lines_handles_multiple_sources():
    lines = list(
        Debug.get_debug_lines(
            [
                ("Player", {"hp": 10}),
                ("Camera", {"scale": 1.0}),
            ]
        )
    )
    assert lines == [
        "DEBUG MODE",
        "===============================",
        "Player",
        "hp: 10",
        "",
        "Camera",
        "scale: 1.0",
        "",
    ]


def test_get_debug_lines_handles_a_source_with_no_info():
    lines = list(Debug.get_debug_lines([("Empty", {})]))
    assert lines == [
        "DEBUG MODE",
        "===============================",
        "Empty",
        "",
    ]


# ── draw_debug_background ──────────────────────────────────────────────


def test_draw_debug_background_darkens_the_target_area():
    surface = pygame.Surface((100, 100))
    surface.fill((255, 255, 255))

    Debug.draw_debug_background(surface, width=30, height=20)

    # background rect starts at (MARGIN, MARGIN) = (10, 10); alpha=150
    # black over white blends to exactly (105, 105, 105) (verified empirically)
    assert surface.get_at((15, 15)) == (105, 105, 105, 255)


def test_draw_debug_background_does_not_touch_area_outside_the_panel():
    surface = pygame.Surface((100, 100))
    surface.fill((255, 255, 255))

    Debug.draw_debug_background(surface, width=30, height=20)

    assert surface.get_at((90, 90)) == (255, 255, 255, 255)


# ── draw_debug_border ───────────────────────────────────────────────────


def test_draw_debug_border_draws_a_white_outline():
    surface = pygame.Surface((100, 100))
    surface.fill((0, 0, 0))

    Debug.draw_debug_border(surface, width=30, height=20)

    # border starts at (MARGIN - BORDER_WIDTH) = (8, 8)
    assert surface.get_at((8, 8)) == pygame.Color("white")


def test_draw_debug_border_does_not_fill_the_interior():
    surface = pygame.Surface((100, 100))
    surface.fill((0, 0, 0))

    Debug.draw_debug_border(surface, width=30, height=20)

    # well inside the bordered rect, away from the 2px outline
    assert surface.get_at((25, 15)) == (0, 0, 0, 255)


# ── draw_debug_text ─────────────────────────────────────────────────────


def test_draw_debug_text_stacks_surfaces_vertically(font):
    """Renders with an explicit background color so every pixel in each
    line's surface is deterministically foreground-or-background (not
    transparent), making exact pixel checks reliable regardless of glyph
    shapes."""
    surface = pygame.Surface((200, 200))
    line_a = font.render("AAAA", True, "white", (50, 50, 50))
    line_b = font.render("BBBB", True, "white", (80, 80, 80))

    Debug.draw_debug_text(surface, [line_a, line_b])

    # first line's top-left lands at (MARGIN+PADDING, MARGIN+PADDING) = (20, 20)
    assert surface.get_at((20, 20)) == (50, 50, 50, 255)
    # second line starts line_a.get_height() lower, with its own bg color
    second_line_y = 20 + line_a.get_height()
    assert surface.get_at((20, second_line_y)) == (80, 80, 80, 255)


# ── draw (full integration) ─────────────────────────────────────────────


def test_draw_renders_background_border_and_text_without_raising(font):
    surface = pygame.Surface((300, 300))
    surface.fill((0, 0, 0))

    Debug.draw(surface, font, [("Player", {"hp": 10})])

    # border should be visible somewhere near the top-left corner
    assert surface.get_at((8, 8)) == pygame.Color("white")


# ── FrameStats ───────────────────────────────────────────────────────────


class _FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def _stats(window: float = 1.0) -> tuple[FrameStats, _FakeClock]:
    clock = _FakeClock()
    return FrameStats(window_seconds=window, clock=clock), clock


def test_frame_stats_are_none_before_a_frame_time_exists():
    stats, _ = _stats()
    stats.tick()  # only starts the clock

    assert stats.frame_count == 0
    assert stats.fps is None
    assert stats.average_ms is None
    assert stats.worst_ms is None
    assert stats.lines() == ["FPS: -", "Frame avg: - ms", "Frame worst: - ms"]


def test_frame_stats_report_fps_average_and_worst():
    stats, clock = _stats()
    stats.tick()
    for step in (0.010, 0.010, 0.030):  # 10, 10 and 30 ms frames
        clock.now += step
        stats.tick()

    assert stats.frame_count == 3
    assert stats.average_ms == pytest.approx(50 / 3)
    assert stats.worst_ms == pytest.approx(30)
    assert stats.fps == pytest.approx(60)
    assert stats.lines() == ["FPS: 60", "Frame avg: 16.67 ms", "Frame worst: 30.00 ms"]


def test_frame_stats_forget_frames_older_than_the_window():
    stats, clock = _stats(window=1.0)
    stats.tick()
    clock.now += 0.5  # one slow 500 ms frame
    stats.tick()
    for _ in range(60):  # then 60 frames of 20 ms = 1.2 s
        clock.now += 0.020
        stats.tick()

    assert stats.worst_ms == pytest.approx(20)  # the slow one is gone
    assert stats.average_ms == pytest.approx(20)
    assert 50 <= stats.frame_count <= 51  # 1.0 s / 20 ms, boundary frame either way


def test_frame_stats_worst_frame_stays_until_it_leaves_the_window():
    stats, clock = _stats(window=1.0)
    stats.tick()
    clock.now += 0.2
    stats.tick()
    for _ in range(10):
        clock.now += 0.050
        stats.tick()

    assert stats.worst_ms == pytest.approx(200)


def test_frame_stats_reject_a_non_positive_window():
    with pytest.raises(AssertionError):
        FrameStats(window_seconds=0)


# ── fonts ────────────────────────────────────────────────────────────────


def test_get_font_creates_a_font_once_per_key():
    Debug.clear_font_cache()

    assert Debug.get_font() is Debug.get_font()
    assert Debug.get_font(size=12) is not Debug.get_font(size=14)


def test_get_font_does_not_rebuild_a_font_each_call(monkeypatch):
    Debug.clear_font_cache()
    created = []
    real_font = pygame.font.Font

    def counting_font(*args):
        created.append(args)
        return real_font(*args)

    monkeypatch.setattr(pygame.font, "Font", counting_font)

    for _ in range(5):
        Debug.get_font()

    assert len(created) == 1


def test_get_font_recreates_a_font_killed_by_font_quit():
    Debug.clear_font_cache()
    old = Debug.get_font()
    pygame.font.quit()
    try:
        pygame.font.init()
        new = Debug.get_font()
        assert new is not old
        assert new.get_height() > 0
        assert Debug.get_font() is new
    finally:
        if not pygame.font.get_init():
            pygame.font.init()
        Debug.clear_font_cache()


def test_get_font_system_fonts_are_cached_and_kept_apart(monkeypatch):
    Debug.clear_font_cache()
    calls = []

    def fake_sysfont(name, size):
        calls.append((name, size))
        return pygame.font.Font(None, size)

    monkeypatch.setattr(pygame.font, "SysFont", fake_sysfont)

    first = Debug.get_font("Consolas", 20, system=True)
    second = Debug.get_font("Consolas", 20, system=True)

    assert first is second
    assert calls == [("Consolas", 20)]
    assert Debug.get_font(None, 20) is not first


# ── draw_frame_stats ─────────────────────────────────────────────────────


def test_draw_frame_stats_draws_a_panel_at_the_top_right():
    stats, clock = _stats()
    stats.tick()
    clock.now += 0.016
    stats.tick()
    surface = pygame.Surface((400, 300))
    surface.fill((0, 0, 0))

    Debug.draw_frame_stats(surface, stats)

    # Border: its top-right corner pixel sits MARGIN from the right edge.
    assert surface.get_at((400 - Debug.MARGIN - 1, Debug.MARGIN)) == pygame.Color(
        "white"
    )
    # Nothing is drawn on the left half (the game's own panel lives there).
    assert surface.get_at((Debug.MARGIN, Debug.MARGIN)) == (0, 0, 0, 255)


def test_draw_frame_stats_works_with_no_frames_recorded_yet():
    stats, _ = _stats()
    surface = pygame.Surface((400, 300))

    Debug.draw_frame_stats(surface, stats)  # must not raise


def test_draw_still_takes_the_games_own_info_list(font):
    """Backward compatible: a game's draw_debug() keeps calling
    Debug.draw(surface, font, info) with no frame stats argument."""
    surface = pygame.Surface((300, 300))
    surface.fill((0, 0, 0))

    Debug.draw(surface, font, [("Game", {"enemies": 3})])

    assert surface.get_at((8, 8)) == pygame.Color("white")
