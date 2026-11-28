"""The browser helpers, against a fake `platform.window` (see conftest.py)."""

from __future__ import annotations

import sys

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
    web.set_fullscreen(False)
    browser.settle()
    assert (browser.document.enter_calls, browser.document.exit_calls) == (0, 0)


def test_a_refused_request_is_reported_once(browser):
    web.set_fullscreen(True)
    assert not web.take_fullscreen_failure()
    browser.reject()
    assert web.take_fullscreen_failure()
    assert not web.take_fullscreen_failure()
    assert not web.is_fullscreen()


def test_the_page_script_blocks_the_browsers_own_f11(browser):
    web.set_fullscreen(True)
    script = browser.evals[-1]
    assert '"F11"' in script and "preventDefault" in script
    assert ".catch(" in script  # a refused request must not go unhandled


def test_take_fullscreen_failure_before_any_request_names_the_missing_call(browser):
    with pytest.raises(AssertionError, match=r"set_fullscreen\(\)"):
        web.take_fullscreen_failure()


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
