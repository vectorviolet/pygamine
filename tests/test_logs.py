"""pygamine.app.logs: session log files, the crash report and the next-start notice."""

from __future__ import annotations

import asyncio
import faulthandler
import logging
import os
import subprocess
import sys
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pygame
import pytest

import pygamine
from pygamine.app import logs
from pygamine.app.application import Application
from pygamine.app.notice import CRASH_NOTICE_NO_BUTTON_TEXT, CRASH_NOTICE_TEXT

ROOT = Path(pygamine.__file__).resolve().parents[1]
REAL_NOW = logs._now


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    """Source-run folder under tmp_path, a fixed clock, no real message box or
    faulthandler change (pytest uses it), and everything undone afterwards."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(logs, "_now", lambda: datetime(2026, 12, 27, 15, 4, 11))
    monkeypatch.setattr(faulthandler, "enable", lambda **kwargs: None)
    monkeypatch.setattr(faulthandler, "disable", lambda: None)
    monkeypatch.setattr(sys, "excepthook", lambda *args: None)
    monkeypatch.setattr(threading, "excepthook", lambda args: None)
    monkeypatch.delenv("ANDROID_ARGUMENT", raising=False)
    logs._reset()
    yield
    logs._reset()


@pytest.fixture
def box(monkeypatch) -> list[dict]:
    """The message boxes asked for; each one is answered with "Close"."""
    calls: list[dict] = []

    def message_box(title, message, **kwargs):
        calls.append({"title": title, "message": message, **kwargs})
        return 1

    monkeypatch.setattr(pygame.display, "message_box", message_box)
    monkeypatch.setattr(pygame.display, "quit", lambda: None)
    return calls


def _old_log(folder: Path, name: str, ended: bool) -> Path:
    folder.mkdir(exist_ok=True)
    path = folder / name
    last = f"INFO pygamine.app.logs: {logs.CLEAN_EXIT_LINE}" if ended else "INFO x: y"
    path.write_text(f"2026-01-01 00:00:00,000 {last}\n", encoding="utf-8")
    return path


def _raise_into_hook() -> None:
    try:
        raise KeyError("boom")
    except KeyError:
        sys.excepthook(*sys.exc_info())


def test_setup_creates_the_file_with_the_header(tmp_path):
    path = logs.setup("mygame", "1.2.3")

    assert path == tmp_path.resolve() / "logs" / "2026-12-27_15-04-11.log"
    assert logs.log_path() == path
    assert logs.logs_folder() == path.parent
    text = path.read_text(encoding="utf-8")
    assert "mygame 1.2.3" in text
    assert f"pygame-ce {pygame.version.ver}" in text
    assert "source" in text


def test_the_root_logger_writes_info_to_the_file():
    path = logs.setup("mygame", "1")
    logging.getLogger("somegame.net").info("connected to %s", "host")
    logging.getLogger("somegame.net").debug("not this")

    text = path.read_text(encoding="utf-8")
    assert "INFO somegame.net: connected to host" in text
    assert "not this" not in text


def test_a_second_setup_changes_nothing():
    first = logs.setup("mygame", "1")
    hook = sys.excepthook
    handlers = list(logging.getLogger().handlers)

    assert logs.setup("other", "2") == first
    assert sys.excepthook is hook
    assert logging.getLogger().handlers == handlers
    assert len(list(first.parent.iterdir())) == 1


def test_a_packaged_build_logs_in_the_user_data_folder(monkeypatch, tmp_path):
    monkeypatch.setattr(
        logs, "packaged_data_dir", lambda game, sub, vendor: tmp_path / game / sub
    )
    path = logs.setup("mygame", "1")
    assert path.parent == (tmp_path / "mygame" / "logs").resolve()


def test_a_bad_game_name_is_refused_before_anything_changes(tmp_path):
    hook = sys.excepthook
    with pytest.raises(ValueError):
        logs.setup("../elsewhere", "1")
    assert sys.excepthook is hook
    assert not (tmp_path / "logs").exists()


def test_two_sessions_in_the_same_second_get_their_own_files():
    first = logs.setup("mygame", "1")
    logs._reset()
    second = logs.setup("mygame", "1")
    assert second.name == "2026-12-27_15-04-11_2.log"
    assert first.exists()


def test_a_local_clock_set_back_keeps_the_session_order(monkeypatch):
    utc = [datetime(2026, 10, 25, 0, 30, tzinfo=UTC)]

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is not None:
                return utc[0].astimezone(tz)
            # Local time: UTC+3 until 01:00 UTC, then UTC+2.
            hours = 3 if utc[0].hour < 1 else 2
            return (utc[0] + timedelta(hours=hours)).replace(tzinfo=None)

    monkeypatch.setattr(logs, "datetime", Clock)
    monkeypatch.setattr(logs, "_now", REAL_NOW)
    first = logs.setup("mygame", "1")  # local 03:30
    logs.end_session()
    logs._reset()
    utc[0] = datetime(2026, 10, 25, 1, 0, tzinfo=UTC)  # local 03:00
    second = logs.setup("mygame", "1")

    assert second.name > first.name
    assert logs.previous_session_crashed() is False
    logs._reset()
    utc[0] += timedelta(minutes=1)
    logs.setup("mygame", "1")
    assert logs.previous_session_crashed() is True  # the second one, not the first


def test_rotation_keeps_the_newest_ten_and_leaves_other_files(tmp_path):
    folder = tmp_path / "logs"
    old = [_old_log(folder, f"2026-01-{d:02}_10-00-00.log", True) for d in range(1, 13)]
    other = folder / "server.log"
    other.write_text("not ours", encoding="utf-8")

    new = logs.setup("mygame", "1")

    left = {p.name for p in folder.iterdir()}
    assert left == {p.name for p in old[3:]} | {new.name, "server.log"}
    assert len(left - {"server.log"}) == logs.KEEP_SESSIONS


def test_an_uncaught_exception_is_logged_and_shown(box, monkeypatch):
    seen = []
    monkeypatch.setattr(sys, "excepthook", lambda *args: seen.append(args[0]))
    path = logs.setup("mygame", "1")

    _raise_into_hook()

    text = path.read_text(encoding="utf-8")
    assert "Traceback (most recent call last)" in text
    assert "KeyError: 'boom'" in text
    assert logs.CLEAN_EXIT_LINE not in text
    assert box == [
        {
            "title": "mygame crashed",
            "message": f"mygame crashed. A log was saved to {path}.",
            "message_type": "error",
            "buttons": ("Open logs folder", "Close"),
            "return_button": 0,
            "escape_button": 1,
        }
    ]
    assert seen == [KeyError]  # the previous hook still ran


def test_the_open_button_opens_the_folder(box, monkeypatch):
    opened = []
    monkeypatch.setattr(pygame.display, "message_box", lambda *a, **k: 0)
    monkeypatch.setattr(logs, "_show_folder", opened.append)
    logs.setup("mygame", "1")
    _raise_into_hook()
    assert opened == [logs.logs_folder()]


def test_a_failing_message_box_only_goes_to_the_log(box, monkeypatch):
    def no_video(*args, **kwargs):
        raise pygame.error("No message system available")

    seen = []
    monkeypatch.setattr(sys, "excepthook", lambda *args: seen.append(args[0]))
    monkeypatch.setattr(pygame.display, "message_box", no_video)
    path = logs.setup("mygame", "1")
    _raise_into_hook()
    assert "No message system available" in path.read_text(encoding="utf-8")
    assert seen == [KeyError]


def _fail() -> None:
    raise KeyError("boom")


def test_run_guarded_reports_the_exception_once_and_exits_1(box, monkeypatch):
    seen = []
    monkeypatch.setattr(sys, "excepthook", lambda *args: seen.append(args[0]))
    path = logs.setup("mygame", "1")

    with pytest.raises(SystemExit) as exit_info:
        logs.run_guarded(_fail)

    assert exit_info.value.code == 1
    assert seen == [KeyError]
    assert len(box) == 1
    assert "KeyError: 'boom'" in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("stop", [SystemExit(3), KeyboardInterrupt()])
def test_run_guarded_lets_a_deliberate_stop_through(monkeypatch, stop):
    seen = []
    monkeypatch.setattr(sys, "excepthook", lambda *args: seen.append(args))

    def main() -> None:
        raise stop

    with pytest.raises(type(stop)) as raised:
        logs.run_guarded(main)

    assert raised.value is stop
    assert seen == []


def test_ctrl_c_is_not_a_crash(box):
    path = logs.setup("mygame", "1")
    sys.excepthook(KeyboardInterrupt, KeyboardInterrupt(), None)
    assert box == []
    assert logs.CLEAN_EXIT_LINE in path.read_text(encoding="utf-8")


def test_a_thread_crash_is_only_logged(box):
    path = logs.setup("mygame", "1")

    def fail() -> None:
        raise RuntimeError("in the thread")

    thread = threading.Thread(target=fail, name="net")
    thread.start()
    thread.join()

    text = path.read_text(encoding="utf-8")
    assert "Uncaught exception in thread net" in text
    assert "RuntimeError: in the thread" in text
    assert box == []


@pytest.mark.parametrize("ended", [True, False])
def test_previous_session_crashed_reads_the_newest_log(tmp_path, ended):
    _old_log(tmp_path / "logs", "2026-01-01_10-00-00.log", not ended)
    _old_log(tmp_path / "logs", "2026-01-02_10-00-00.log", ended)
    logs.setup("mygame", "1")
    assert logs.previous_session_crashed() is not ended


@pytest.mark.parametrize("running", [True, False])
def test_a_previous_session_still_running_is_not_a_crash(monkeypatch, running):
    first = logs.setup("mygame", "1")
    logs._reset()
    other = os.getpid() + 1
    text = first.read_text(encoding="utf-8")
    first.write_text(text.replace(f"PID {os.getpid()}", f"PID {other}"), "utf-8")
    asked = []
    monkeypatch.setattr(
        logs, "_process_running", lambda pid: asked.append(pid) or running
    )

    logs.setup("mygame", "1")

    assert asked == [other]
    assert logs.previous_session_crashed() is not running


def test_the_process_check_tells_a_running_process_from_an_ended_one():
    child = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
    try:
        assert logs._process_running(child.pid) is True
    finally:
        child.communicate(b"\n")
    assert logs._process_running(child.pid) is False


def test_the_first_session_reports_no_crash():
    logs.setup("mygame", "1")
    assert logs.previous_session_crashed() is False


@pytest.fixture
def no_real_exit(monkeypatch) -> None:
    monkeypatch.setattr(pygame, "quit", lambda: None)
    monkeypatch.setattr(sys, "exit", lambda: None)


class _OneFrame(Application):
    def __init__(self) -> None:
        super().__init__(size=(320, 240), title="Logs", fps=0)

    def update(self) -> None:
        self._is_running = False


def test_the_next_start_shows_the_notice_after_a_crash(tmp_path):
    _old_log(tmp_path / "logs", "2026-01-01_10-00-00.log", ended=False)
    logs.setup("mygame", "1")
    app = _OneFrame()
    app.run()
    assert app.notice.text == CRASH_NOTICE_TEXT


def test_the_notice_names_no_button_where_there_is_none(tmp_path, monkeypatch):
    monkeypatch.setenv("ANDROID_ARGUMENT", "/data/app")
    _old_log(tmp_path / "logs", "2026-01-01_10-00-00.log", ended=False)
    logs.setup("mygame", "1")
    app = _OneFrame()
    app.run()
    assert app.notice.text == CRASH_NOTICE_NO_BUTTON_TEXT


def test_no_notice_after_a_clean_session(tmp_path):
    _old_log(tmp_path / "logs", "2026-01-01_10-00-00.log", ended=True)
    logs.setup("mygame", "1")
    app = _OneFrame()
    app.run()
    assert app.notice.text == ""


def test_application_exit_writes_the_end_line_once(no_real_exit):
    path = logs.setup("mygame", "1")
    app = _OneFrame()
    app.exit()
    app.exit()

    text = path.read_text(encoding="utf-8")
    assert text.count(logs.CLEAN_EXIT_LINE) == 1
    logs._reset()
    logs.setup("mygame", "1")
    assert logs.previous_session_crashed() is False


def test_a_run_logs_the_window_and_the_end_line_when_the_loop_returns():
    path = logs.setup("mygame", "1")
    _OneFrame().run()
    text = path.read_text(encoding="utf-8")
    assert "Window: fullscreen " in text
    assert logs.CLEAN_EXIT_LINE in text


@pytest.mark.parametrize(
    ("system", "command"), [("darwin", "open"), ("linux", "xdg-open")]
)
def test_open_logs_folder_runs_the_platform_opener(monkeypatch, system, command):
    logs.setup("mygame", "1")
    calls = []
    monkeypatch.setattr(subprocess, "Popen", lambda args, **kw: calls.append(args))
    monkeypatch.setattr(sys, "platform", system)
    assert logs.open_logs_folder() is True
    assert calls == [[command, str(logs.logs_folder())]]


def test_open_logs_folder_uses_startfile_on_windows(monkeypatch):
    logs.setup("mygame", "1")
    calls = []
    monkeypatch.setattr(os, "startfile", calls.append, raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    assert logs.open_logs_folder() is True
    assert calls == [logs.logs_folder()]


def test_open_logs_folder_recreates_a_deleted_folder(monkeypatch):
    logs.setup("mygame", "1")
    folder = logs.logs_folder()
    logging.getLogger().handlers[-1].close()
    logs.log_path().unlink()
    folder.rmdir()
    monkeypatch.setattr(logs, "_show_folder", lambda folder: None)
    assert logs.open_logs_folder() is True
    assert folder.is_dir()


def test_a_packaged_linux_build_restores_the_library_path_for_the_opener(monkeypatch):
    logs.setup("mygame", "1")
    envs = []
    monkeypatch.setattr(subprocess, "Popen", lambda args, env: envs.append(env))
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(sys, "_MEIPASS", "bundle", raising=False)
    monkeypatch.setenv("LD_LIBRARY_PATH", "bundle")
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "system")
    logs.open_logs_folder()
    assert envs[0]["LD_LIBRARY_PATH"] == "system"


def test_a_missing_opener_is_reported_not_raised(monkeypatch):
    def missing(*args, **kwargs):
        raise FileNotFoundError("xdg-open")

    logs.setup("mygame", "1")
    monkeypatch.setattr(logs, "_show_folder", missing)
    assert logs.open_logs_folder() is False


def test_android_logs_to_files_but_hides_the_folder_button(box, monkeypatch):
    monkeypatch.setenv("ANDROID_ARGUMENT", "/data/app")
    assert logs.setup("mygame", "1") is not None
    assert logs.can_open_logs_folder() is False
    assert logs.open_logs_folder() is False
    _raise_into_hook()
    assert box[0]["buttons"] == ("Close",)


def test_before_setup_there_is_nothing():
    assert logs.log_path() is None
    assert logs.can_open_logs_folder() is False
    assert logs.open_logs_folder() is False
    assert logs.previous_session_crashed() is False
    logs.end_session()


def test_the_web_writes_no_file_and_shows_no_box(box, browser, tmp_path):
    assert logs.setup("mygame", "1") is None
    assert logs.can_open_logs_folder() is False
    _raise_into_hook()
    assert box == []
    assert not (tmp_path / "logs").exists()


def test_an_unwritable_folder_does_not_stop_the_game(box, tmp_path, caplog):
    (tmp_path / "logs").write_text("a file where the folder goes", encoding="utf-8")
    assert logs.setup("mygame", "1") is None
    assert "No log file" in caplog.text
    _raise_into_hook()
    assert box[0]["message"] == "mygame crashed."
    assert box[0]["buttons"] == ("Close",)


def test_run_async_writes_the_end_line():
    path = logs.setup("mygame", "1")
    asyncio.run(_OneFrame().run_async())
    assert logs.CLEAN_EXIT_LINE in path.read_text(encoding="utf-8")


def test_the_package_exports_the_module():
    assert pygamine.logs is logs


def _run_python(tmp_path: Path, code: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONPATH": str(ROOT), "SDL_VIDEODRIVER": "dummy"}
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
    )


def test_a_real_uncaught_exception_ends_in_the_log(tmp_path):
    # The message box is replaced: a real one would wait for a click.
    code = (
        "import pygame\n"
        "pygame.display.message_box = lambda *a, **k: print('BOX') or 1\n"
        "from pygamine.app import logs\n"
        "logs.setup('mygame', '1')\n"
        "raise RuntimeError('real crash')\n"
    )
    result = _run_python(tmp_path, code)
    (log,) = (tmp_path / "logs").iterdir()
    text = log.read_text(encoding="utf-8")
    assert result.returncode == 1
    assert "BOX" in result.stdout
    assert result.stderr.count("RuntimeError: real crash") == 1
    assert "RuntimeError: real crash" in text
    assert logs.CLEAN_EXIT_LINE not in text


def test_a_native_crash_is_written_by_faulthandler(tmp_path):
    code = (
        "import faulthandler\n"
        "from pygamine.app import logs\n"
        "logs.setup('mygame', '1')\n"
        "faulthandler._sigsegv()\n"
    )
    result = _run_python(tmp_path, code)
    (log,) = (tmp_path / "logs").iterdir()
    assert result.returncode != 0
    assert "most recent call first" in log.read_text(encoding="utf-8")
    logs.setup("mygame", "1")
    assert logs.previous_session_crashed() is True
