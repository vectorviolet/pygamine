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


def test_toggle_fullscreen_enters_then_leaves(browser):
    assert not web.is_fullscreen()
    web.toggle_fullscreen()
    assert web.is_fullscreen()
    assert (browser.document.enter_calls, browser.document.exit_calls) == (1, 0)
    web.toggle_fullscreen()
    assert not web.is_fullscreen()
    assert (browser.document.enter_calls, browser.document.exit_calls) == (1, 1)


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
