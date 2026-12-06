"""The browser helpers, against a fake `platform.window` (see conftest.py)."""

from __future__ import annotations

import sys
import types

import pytest

from pygamine import web


def test_is_web_follows_sys_platform(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    assert not web.is_web()
    monkeypatch.setattr(sys, "platform", "emscripten")
    assert web.is_web()


def test_open_in_new_tab_asks_the_page_for_a_blank_target(browser):
    web.open_in_new_tab("https://example.com")
    assert browser.opened == [("https://example.com", "_blank")]


def test_fullscreen_is_a_request_the_browser_applies_later(browser):
    web.watch_fullscreen()
    assert not web.is_fullscreen()
    web.set_fullscreen(True)
    assert not web.is_fullscreen()  # not yet: the browser has not answered
    browser.settle()
    assert web.is_fullscreen()
    web.toggle_fullscreen()
    assert web.is_fullscreen()
    browser.settle()
    assert not web.is_fullscreen()
    assert (browser.document.enter_calls, browser.document.exit_calls) == (1, 1)


def test_asking_for_the_state_the_page_is_in_changes_nothing(browser):
    web.watch_fullscreen()
    web.set_fullscreen(False)
    browser.settle()
    assert (browser.document.enter_calls, browser.document.exit_calls) == (0, 0)


def test_a_refused_request_is_reported_once(browser):
    web.watch_fullscreen()
    web.set_fullscreen(True)
    assert not web.take_fullscreen_failure()
    browser.reject()
    assert web.take_fullscreen_failure()
    assert not web.take_fullscreen_failure()
    assert not web.is_fullscreen()


def test_the_page_script_blocks_the_browsers_own_f11(browser):
    web.watch_fullscreen()
    script = browser.evals[-1]
    assert '"F11"' in script and "preventDefault" in script
    assert '"F1"' in script  # the browser's help page must not open over the game
    assert ".catch(" in script  # a refused request must not go unhandled


def test_fullscreen_calls_before_watch_fullscreen_name_the_missing_call(browser):
    for call in (
        web.take_fullscreen_failure,
        web.take_fullscreen_change,
        lambda: web.set_fullscreen(True),
    ):
        with pytest.raises(AssertionError, match=r"watch_fullscreen\(\)"):
            call()


def test_watch_fullscreen_asks_for_nothing_and_can_run_twice(browser):
    web.watch_fullscreen()
    state = browser.pygamineFullscreen
    web.watch_fullscreen()  # the page script guards itself
    assert browser.pygamineFullscreen is state
    assert browser.fullscreen_requests == []


def test_every_request_starts_with_a_clean_failure_flag(browser):
    web.watch_fullscreen()
    web.set_fullscreen(True)
    browser.reject()  # a refusal nobody reads
    web.set_fullscreen(True)
    assert not web.take_fullscreen_failure()


def test_fullscreen_changes_are_latched_whatever_their_cause(browser):
    web.watch_fullscreen()
    assert not web.take_fullscreen_change()
    web.set_fullscreen(True)
    browser.settle()
    assert web.take_fullscreen_change()
    assert not web.take_fullscreen_change()
    browser.leave_fullscreen()  # Esc, or a tab switch
    assert web.take_fullscreen_change()


def test_watch_focus_runs_the_page_script_and_loss_is_taken_once(browser):
    web.watch_focus()
    assert len(browser.evals) == 1
    assert not web.take_focus_loss()
    browser.lose_focus(back=True)
    assert web.take_focus_loss()
    assert not web.take_focus_loss()


def test_a_focus_loss_is_kept_even_if_focus_came_back(browser):
    web.watch_focus()
    browser.lose_focus(back=True)
    assert web.is_page_focused()
    assert web.take_focus_loss()


def test_is_page_focused_follows_visibility_and_window_focus(browser):
    assert web.is_page_focused()
    browser.document.focused = False
    assert not web.is_page_focused()
    browser.document.focused = True
    browser.document.hidden = True
    assert not web.is_page_focused()


def test_take_focus_loss_before_watch_focus_names_the_missing_call(browser):
    with pytest.raises(AssertionError, match=r"watch_focus\(\)"):
        web.take_focus_loss()


def test_storage_available_probes_local_storage_and_cleans_up(browser):
    assert web.storage_available()
    assert browser.localStorage.items == {}


def test_storage_available_is_false_when_the_browser_blocks_storage(browser):
    browser.localStorage.blocked = True
    assert not web.storage_available()


def test_storage_available_is_false_off_the_web(monkeypatch):
    import platform

    monkeypatch.delattr(platform, "window", raising=False)
    assert not web.storage_available()


class _FakeCanvas:
    def __init__(self, shown, internal):
        self.width, self.height = internal
        self._shown = shown

    def getBoundingClientRect(self):  # noqa: N802 (the JS name)
        return types.SimpleNamespace(width=self._shown[0], height=self._shown[1])


@pytest.mark.parametrize(
    ("shown", "internal", "expected"),
    [
        ((960, 540), (1920, 1080), 0.5),
        ((1920, 1080), (1920, 1080), 1.0),
        ((3840, 2160), (1920, 1080), 2.0),
        ((0, 0), (1920, 1080), 1.0),
        # uneven CSS scale: the smaller ratio wins
        ((960, 1080), (1920, 1080), 0.5),
        ((1920, 540), (1920, 1080), 0.5),
        # letterboxed box wider than the drawn image
        ((1920, 540), (960, 540), 1.0),
    ],
)
def test_canvas_display_ratio_is_the_smaller_displayed_over_internal(
    monkeypatch, shown, internal, expected
):
    window = types.SimpleNamespace(canvas=_FakeCanvas(shown, internal))
    monkeypatch.setattr(web, "_window", lambda: window)
    assert web.canvas_display_ratio() == expected


def test_canvas_display_ratio_is_one_when_the_page_has_no_canvas(monkeypatch):
    monkeypatch.setattr(web, "_window", lambda: types.SimpleNamespace())
    assert web.canvas_display_ratio() == 1.0
