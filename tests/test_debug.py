"""Unit tests for Debug: the F1 debug-overlay renderer (background panel,
border, and per-source key/value text lines).
"""

from __future__ import annotations

import pygame
import pytest

from pygamine.app.debug import Debug, DebugPanel, FrameStats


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


# ── work time ────────────────────────────────────────────────────────────


def test_work_stats_are_none_before_any_work_was_recorded():
    stats, _ = _stats()

    assert stats.work_average_ms is None
    assert stats.work_worst_ms is None
    assert stats.work_lines() == ["Work avg: - ms", "Work worst: - ms"]


def test_work_time_leaves_out_the_wait_for_the_cap():
    """The frame is 6 ms (the cap), the work in it 2 ms: only the work shows."""
    stats, clock = _stats()
    stats.tick()
    for work in (0.002, 0.002, 0.004):
        stats.begin_work()
        clock.now += work
        stats.end_work()
        clock.now += 0.006 - work  # the pacer's wait
        stats.tick()

    assert stats.average_ms == pytest.approx(6)
    assert stats.work_average_ms == pytest.approx(8 / 3)
    assert stats.work_worst_ms == pytest.approx(4)
    assert stats.work_lines() == ["Work avg: 2.67 ms", "Work worst: 4.00 ms"]


def test_work_time_forgets_frames_older_than_the_window():
    stats, clock = _stats(window=1.0)
    stats.begin_work()
    clock.now += 0.2
    stats.end_work()
    for _ in range(60):
        clock.now += 0.020
        stats.begin_work()
        clock.now += 0.001
        stats.end_work()

    assert stats.work_worst_ms == pytest.approx(1)


def test_end_work_without_begin_work_is_a_bug():
    stats, _ = _stats()

    with pytest.raises(AssertionError):
        stats.end_work()


# ── DebugPanel ───────────────────────────────────────────────────────────


def _panel() -> tuple[DebugPanel, FrameStats, _FakeClock]:
    clock = _FakeClock()
    stats = FrameStats(clock=clock)
    stats.tick()
    clock.now += 0.016
    stats.tick()
    return DebugPanel(clock=clock), stats, clock


def test_panel_draws_at_the_top_right():
    panel, stats, _ = _panel()
    surface = pygame.Surface((400, 300))
    surface.fill((0, 0, 0))

    panel.draw(surface, stats, ["Extra: 1"])

    # Border: its top-right corner pixel sits MARGIN from the right edge.
    assert surface.get_at((400 - Debug.MARGIN - 1, Debug.MARGIN)) == pygame.Color(
        "white"
    )
    # Nothing is drawn on the left half (the game's own panel lives there).
    assert surface.get_at((Debug.MARGIN, Debug.MARGIN)) == (0, 0, 0, 255)


def test_panel_works_with_no_frames_recorded_yet():
    clock = _FakeClock()
    panel = DebugPanel(clock=clock)

    panel.draw(pygame.Surface((400, 300)), FrameStats(clock=clock), [])


def test_panel_keeps_its_surface_while_the_text_is_the_same():
    panel, stats, _ = _panel()
    surface = pygame.Surface((400, 300))

    panel.draw(surface, stats, ["A"])
    first = panel._surface
    panel.draw(surface, stats, ["A"])
    assert panel._surface is first

    panel.draw(surface, stats, ["B"])
    assert panel._surface is not first


def test_panel_refreshes_the_timing_numbers_a_few_times_a_second():
    panel, stats, clock = _panel()
    surface = pygame.Surface((400, 300))
    panel.draw(surface, stats, [])
    shown = list(panel._timing)

    clock.now += 0.1
    stats.tick()  # the numbers change ...
    panel.draw(surface, stats, [])
    assert panel._timing == shown  # ... the panel waits

    clock.now += DebugPanel.REFRESH_SECONDS
    stats.tick()
    panel.draw(surface, stats, [])
    assert panel._timing != shown


def test_panel_shows_the_timing_and_the_given_lines():
    panel, stats, _ = _panel()
    panel.draw(pygame.Surface((400, 300)), stats, ["Extra: 1"])

    assert panel._key == (
        "FPS: 62",
        "Frame avg: 16.00 ms",
        "Frame worst: 16.00 ms",
        "Work avg: - ms",
        "Work worst: - ms",
        "Extra: 1",
    )


# ── borders ──────────────────────────────────────────────────────────────

GRAY = (100, 100, 100, 255)  # the label background darkens it


class _Thing:
    def __init__(self, rect, active=True, children=(), name="game_object"):
        self.rect = pygame.Rect(rect)
        self.active = active
        self.children = tuple(children)
        self.name = name


def test_collect_objects_keeps_active_objects_with_a_size_in_draw_order():
    child = _Thing((12, 12, 4, 4), name="icon")
    unnamed = _Thing((30, 30, 4, 4))
    things = [
        ("a", _Thing((10, 10, 50, 20), children=[child, unnamed])),
        ("hidden", _Thing((0, 0, 9, 9), active=False)),
        ("empty", _Thing((0, 0, 0, 9))),
        ("no_rect", object()),
    ]

    found = Debug.collect_objects(things)

    assert [o.name for o in found] == ["a", "a/icon", "a/_Thing"]
    assert found[0].rect == pygame.Rect(10, 10, 50, 20)


def test_object_at_returns_the_topmost_object_under_the_point():
    objects = Debug.collect_objects(
        [("back", _Thing((0, 0, 100, 100))), ("front", _Thing((10, 10, 20, 20)))]
    )

    top = Debug.object_at(objects, (15, 15))
    back = Debug.object_at(objects, (50, 50))
    nothing = Debug.object_at(objects, (150, 50))
    assert top is not None and top.name == "front"
    assert back is not None and back.name == "back"
    assert nothing is None


def test_draw_borders_outlines_objects_and_highlights_the_hovered_one():
    surface = pygame.Surface((200, 200))
    surface.fill(GRAY)
    objects = Debug.collect_objects(
        [("a", _Thing((20, 100, 40, 30))), ("b", _Thing((100, 100, 40, 30)))]
    )

    Debug.draw_borders(surface, objects, objects[1])

    assert surface.get_at((20, 100)) == Debug.GIZMO_COLOR
    assert surface.get_at((100, 100)) == Debug.HOVER_COLOR
    # The label sits above the hovered rect: something is drawn there.
    assert surface.get_at((102, 90)) != GRAY


def test_draw_rect_and_circle_helpers_draw_outlines_and_labels():
    surface = pygame.Surface((200, 200))
    surface.fill(GRAY)

    Debug.draw_rect(surface, (50, 100, 40, 30), (255, 0, 0), label="tower")
    Debug.draw_circle(surface, (150, 100), 20, (0, 0, 255), label="range")
    Debug.draw_label(surface, "hello", (5, 5))

    assert surface.get_at((50, 100)) == (255, 0, 0)
    assert surface.get_at((130, 100)) == (0, 0, 255)  # circle's left point
    assert surface.get_at((52, 90)) != GRAY  # label above the rect
    assert surface.get_at((7, 8)) != GRAY  # label at the position


def test_a_label_without_room_above_goes_below_and_stays_on_the_surface():
    surface = pygame.Surface((100, 100))
    surface.fill(GRAY)

    Debug.draw_rect(surface, (0, 0, 30, 10), label="top-left")

    assert surface.get_at((2, 12)) != GRAY  # just below the rect
    Debug.draw_label(surface, "far away", (5000, 5000))  # clamped, no error


def test_labels_are_rendered_once_and_the_cache_is_bounded():
    Debug.clear_font_cache()
    first = Debug._label_surface("x", "white")

    assert Debug._label_surface("x", "white") is first
    for number in range(Debug.LABEL_CACHE_SIZE + 5):
        Debug._label_surface(str(number), "white")
    assert len(Debug._labels) <= Debug.LABEL_CACHE_SIZE


def test_draw_still_takes_the_games_own_info_list(font):
    """Backward compatible: a game's draw_debug() keeps calling
    Debug.draw(surface, font, info) with no frame stats argument."""
    surface = pygame.Surface((300, 300))
    surface.fill((0, 0, 0))

    Debug.draw(surface, font, [("Game", {"enemies": 3})])

    assert surface.get_at((8, 8)) == pygame.Color("white")


def test_a_child_that_is_also_a_panel_object_is_collected_once():
    """PanelLoader both parents a child and adds it to the panel."""
    grandchild = _Thing((12, 12, 2, 2), name="g")
    child = _Thing((11, 11, 6, 6), children=[grandchild], name="c")
    parent = _Thing((10, 10, 50, 20), children=[child])
    inner = _Thing((13, 13, 1, 1), name="inner")
    child.children = (*child.children, inner)  # a child that is only a child
    items = [("parent", parent), ("child", child), ("grandchild", grandchild)]

    found = Debug.collect_objects(items)

    assert [o.name for o in found] == ["parent", "child", "child/inner", "grandchild"]


def test_a_shared_child_is_collected_once_at_any_depth():
    leaf = _Thing((12, 12, 2, 2), name="leaf")
    middle = _Thing((11, 11, 6, 6), children=[leaf], name="middle")
    top = _Thing((10, 10, 50, 20), children=[middle, leaf])

    found = Debug.collect_objects([("top", top)])

    assert [o.name for o in found] == ["top", "top/middle", "top/middle/leaf"]


def test_labels_of_shapes_outside_the_surface_are_not_drawn():
    surface = pygame.Surface((100, 100))
    surface.fill(GRAY)

    Debug.draw_rect(surface, (500, 500, 30, 10), label="far")
    Debug.draw_circle(surface, (-300, 50), 20, label="far")
    Debug.draw_rect(surface, (-300, 50, 30, 10), label="far")

    assert all(
        surface.get_at((x, y)) == GRAY for x in range(100) for y in range(100)
    )  # no label at the edges


def test_a_partly_visible_shape_keeps_its_clamped_label():
    surface = pygame.Surface((100, 100))
    surface.fill(GRAY)

    Debug.draw_rect(surface, (-20, 50, 40, 20), label="partly")

    assert surface.get_at((1, 45)) != GRAY or surface.get_at((1, 41)) != GRAY


def test_debug_lines_with_newlines_are_split_into_panel_lines():
    panel, stats, _ = _panel()

    panel.draw(pygame.Surface((400, 300)), stats, ["a\nb", "c"])

    assert panel._key[-3:] == ("a", "b", "c")
