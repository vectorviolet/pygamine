"""Session log files and a crash report.

A game turns it on with one call at startup, before anything that can fail::

    from pygamine.app import logs

    logs.setup("mygame", "1.2.0")

and the entry point runs through `run_guarded(main)`, so a packaged build shows
one crash dialog.

From then on the root `logging` logger writes to one file per session (the
newest `KEEP_SESSIONS` are kept), in the game's user data folder in a packaged
build (`packaged_data_dir(game, "logs")`) and in `logs/` in the current folder
from source (git-ignore it). On the web there are no files: it all goes to the
browser console.

An uncaught exception writes its traceback to the log. On the main thread it
also opens a system message box; a crash on another thread is only logged.
`faulthandler` writes native crashes to the same file. `Application` logs the end of a session that ends normally; when the
previous session's log has no such line, and the process that wrote it is
gone, it shows a notice on the next start (`previous_session_crashed()`). The logs stay on the player's computer and can
contain player names and server addresses.

Nothing here raises for a disk, console or message box problem: without a
writable folder the game runs on and logs to stderr.
"""

from __future__ import annotations

import faulthandler
import logging
import os
import platform
import re
import subprocess
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import TracebackType
from typing import Any

import pygame

from pygamine import web
from pygamine.assets.paths import is_packaged, packaged_data_dir
from pygamine.assets.version import pygamine_version

logger = logging.getLogger(__name__)

KEEP_SESSIONS = 10
CLEAN_EXIT_LINE = "session ended normally"

_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
# Only files with this name are read or deleted: a source run's `logs/` folder
# may hold other logs.
_LOG_NAME = re.compile(r"^(\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2})(?:_(\d+))?\.log$")


def _now() -> datetime:
    # UTC, so the names stay in session order when the local clock is changed
    # (daylight saving, time zones).
    return datetime.now(UTC)


@dataclass
class _Session:
    game: str
    folder: Path | None  # None: no log file (web, or the folder isn't writable)
    path: Path | None
    previous_crashed: bool
    handlers: list[logging.Handler]
    root_level: int
    excepthook: Callable[..., Any]
    threading_excepthook: Callable[..., Any]
    ended: bool = False


_session: _Session | None = None


def setup(game: str, version: str, *, vendor: str = "VectorViolet") -> Path | None:
    """Starts this session's log and crash report for `game` (the folder name
    also used for saves) at `version`. Returns the log file, or None when there
    is none (the web, or a folder that can't be written). A second call changes
    nothing and returns the same. Raises ValueError for a `game` or `vendor`
    that isn't one plain folder name."""
    global _session
    if _session is not None:
        return _session.path
    # Also checks the names, so it runs before anything is changed.
    packaged = packaged_data_dir(game, "logs", vendor=vendor)
    folder, path, previous_crashed = None, None, False
    handler: logging.FileHandler | None = None
    error: OSError | None = None
    if not web.is_web():
        try:
            folder = (packaged or Path("logs")).resolve()
            path, handler, previous_crashed = _open_session_file(folder)
        except OSError as caught:
            folder, error = None, caught
    root = logging.getLogger()
    _session = _Session(
        game,
        folder,
        path,
        previous_crashed,
        _add_handlers(root, handler),
        root.level,
        sys.excepthook,
        threading.excepthook,
    )
    if root.level == logging.NOTSET or root.level > logging.INFO:
        root.setLevel(logging.INFO)
    logger.setLevel(logging.INFO)  # the end line must not be filtered out
    _install_hooks(handler)
    _log_header(game, version)
    if error is not None:
        logger.warning("No log file: %s", error)
    return path


def _install_hooks(file_handler: logging.FileHandler | None) -> None:
    sys.excepthook = _excepthook
    threading.excepthook = _threading_excepthook
    if file_handler is not None:
        assert file_handler.stream is not None, "opened without delay"
        faulthandler.enable(file=file_handler.stream, all_threads=True)


def run_guarded(main: Callable[[], object]) -> None:
    """Runs the game's `main()` and hands an uncaught exception to
    `sys.excepthook` itself, then exits with code 1. A windowed PyInstaller
    build otherwise shows its bootloader's own traceback dialog after the crash
    box. SystemExit and KeyboardInterrupt pass through."""
    try:
        main()
    except Exception:
        sys.excepthook(*sys.exc_info())
        sys.exit(1)


def _sort_key(path: Path) -> tuple[str, int]:
    match = _LOG_NAME.match(path.name)
    assert match is not None
    return match[1], int(match[2] or 1)


def _session_files(folder: Path) -> list[Path]:
    """The session logs in `folder`, oldest first."""
    found = [p for p in folder.iterdir() if _LOG_NAME.match(p.name) and p.is_file()]
    return sorted(found, key=_sort_key)


def _process_running(pid: int) -> bool:
    if sys.platform == "win32":
        # Not os.kill(pid, 0): on Windows signal 0 is Ctrl+C.
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        handle = kernel32.OpenProcess(0x1000, False, pid)  # query limited info
        if not handle:
            return ctypes.get_last_error() == 5  # access denied: it exists
        code = wintypes.DWORD()
        ok = kernel32.GetExitCodeProcess(wintypes.HANDLE(handle), ctypes.byref(code))
        kernel32.CloseHandle(wintypes.HANDLE(handle))
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except (OSError, OverflowError):
        return False
    return True


def _crashed(path: Path) -> bool:
    """Whether the session that wrote `path` ended without saying so."""
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return False  # unreadable: don't report a crash nobody can look up
    mark = f" INFO {__name__}: "
    if any(line.endswith(mark + CLEAN_EXIT_LINE) for line in lines):
        return False
    for line in lines:
        pid = line.partition(f"{mark}PID ")[2]
        if pid.isdecimal():
            # Our own number was reused from a session that is gone.
            return int(pid) == os.getpid() or not _process_running(int(pid))
    return True


def _create_file(folder: Path) -> Path:
    """A new, empty log file named after the time, never an existing one."""
    stamp = _now().strftime("%Y-%m-%d_%H-%M-%S")
    path = folder / f"{stamp}.log"
    number = 1
    while True:
        try:
            path.open("x").close()
            return path
        except FileExistsError:
            number += 1
            path = folder / f"{stamp}_{number}.log"


def _open_session_file(folder: Path) -> tuple[Path, logging.FileHandler, bool]:
    """This session's file and handler, and whether the previous one crashed.
    Deletes the sessions beyond `KEEP_SESSIONS`."""
    folder.mkdir(parents=True, exist_ok=True)
    earlier = _session_files(folder)
    previous_crashed = bool(earlier) and _crashed(earlier[-1])
    path = _create_file(folder)
    # Appends, so faulthandler's direct writes and the handler's don't overwrite
    # each other.
    handler = logging.FileHandler(path, mode="a", encoding="utf-8")
    for old in earlier[: max(0, len(earlier) - (KEEP_SESSIONS - 1))]:
        try:
            old.unlink()
        except OSError as error:  # e.g. open in another instance on Windows
            logger.warning("Could not delete the old log %s: %s", old, error)
    return path, handler, previous_crashed


def _add_handlers(
    root: logging.Logger, file_handler: logging.Handler | None
) -> list[logging.Handler]:
    """Attaches the file handler, and a console one when the root logger had
    none: warnings keep reaching stderr next to the file, and without a file
    everything goes there."""
    added: list[logging.Handler] = []
    # A windowed packaged build has no stderr at all.
    if not root.handlers and sys.stderr is not None:
        console = logging.StreamHandler(sys.stderr)
        console.setLevel(logging.INFO if file_handler is None else logging.WARNING)
        if file_handler is not None:
            # Python's own excepthook prints the traceback there already.
            console.addFilter(lambda record: not hasattr(record, "crash"))
        added.append(console)
    if file_handler is not None:
        file_handler.setLevel(logging.INFO)
        added.append(file_handler)
    for handler in added:
        handler.setFormatter(logging.Formatter(_FORMAT))
        root.addHandler(handler)
    return added


def _log_header(game: str, version: str) -> None:
    try:
        logger.info("PID %d", os.getpid())  # read by _crashed()
        logger.info("%s %s, pygamine %s", game, version, pygamine_version())
        logger.info(
            "OS: %s %s (%s)", platform.system(), platform.release(), platform.version()
        )
        logger.info(
            "Python %s, pygame-ce %s, SDL %s, %s",
            platform.python_version(),
            pygame.version.ver,
            ".".join(map(str, pygame.get_sdl_version())),
            "packaged" if is_packaged() else "source",
        )
        surface = pygame.display.get_surface() if pygame.display.get_init() else None
        if surface is not None:
            logger.info("Window: %dx%d", *surface.get_size())
    except Exception:  # a header must never stop the game from starting
        logger.warning("Could not write the whole log header", exc_info=True)


def log_path() -> Path | None:
    """This session's log file, None without one or before `setup()`."""
    return None if _session is None else _session.path


def logs_folder() -> Path | None:
    """The folder the logs are in, None without one or before `setup()`."""
    return None if _session is None else _session.folder


def previous_session_crashed() -> bool:
    """True when the session before this one left no `CLEAN_EXIT_LINE` and its
    process is gone. False before `setup()`, on the web and on the first
    session."""
    return _session is not None and _session.previous_crashed


def end_session() -> None:
    """Logs `CLEAN_EXIT_LINE`, once. `Application` calls it when the game ends
    normally; a game that quits some other way calls it itself. Does nothing
    before `setup()`."""
    if _session is not None and not _session.ended:
        _session.ended = True
        logger.info(CLEAN_EXIT_LINE)


def _is_android() -> bool:
    return sys.platform == "android" or "ANDROID_ARGUMENT" in os.environ


def can_open_logs_folder() -> bool:
    """Whether to offer a "Logs" button: `setup()` has a log folder and the
    platform can show it (not the web, not Android)."""
    return logs_folder() is not None and not web.is_web() and not _is_android()


def open_logs_folder() -> bool:
    """Shows the logs folder in the file manager, creating it if it is gone.
    False, with a warning in the log, when it can't."""
    folder = logs_folder()
    if folder is None or not can_open_logs_folder():
        logger.warning("There is no logs folder to open")
        return False
    try:
        folder.mkdir(parents=True, exist_ok=True)
        _show_folder(folder)
    except OSError:
        logger.warning("Could not open the logs folder %s", folder, exc_info=True)
        return False
    return True


def _show_folder(folder: Path) -> None:
    if sys.platform == "win32":
        os.startfile(folder)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(folder)])
    else:
        env = dict(os.environ)
        if is_packaged():
            # PyInstaller points it at the bundled libraries, which the file
            # manager must not load.
            original = env.pop("LD_LIBRARY_PATH_ORIG", None)
            env.pop("LD_LIBRARY_PATH", None)
            if original is not None:
                env["LD_LIBRARY_PATH"] = original
        subprocess.Popen(["xdg-open", str(folder)], env=env)


def _show_crash_box(session: _Session) -> None:
    """The "it crashed" message box. A failure only goes to the log: the notice
    on the next start still tells the player."""
    if web.is_web():
        return
    try:
        message = f"{session.game} crashed."
        if session.path is not None:
            message += f" A log was saved to {session.path}."
        can_open = can_open_logs_folder()
        buttons = ("Open logs folder", "Close") if can_open else ("Close",)
        choice = pygame.display.message_box(
            f"{session.game} crashed",
            message,
            message_type="error",
            buttons=buttons,
            return_button=0,
            escape_button=len(buttons) - 1,
        )
        if can_open and choice == 0:
            open_logs_folder()
    except Exception:
        logger.warning("Could not show the crash message box", exc_info=True)


def _log_crash(
    message: str,
    exc_type: type[BaseException],
    value: BaseException,
    traceback: TracebackType | None,
) -> None:
    logger.critical(
        message, exc_info=(exc_type, value, traceback), extra={"crash": True}
    )


def _excepthook(
    exc_type: type[BaseException],
    value: BaseException,
    traceback: TracebackType | None,
) -> None:
    session = _session
    assert session is not None, "the hook is only installed by setup()"
    try:
        if issubclass(exc_type, KeyboardInterrupt):
            end_session()  # stopped on purpose
        else:
            _log_crash("Uncaught exception", exc_type, value, traceback)
            # A fullscreen window can cover the box, and the game is over anyway.
            if not web.is_web():
                pygame.display.quit()
            _show_crash_box(session)
    finally:
        session.excepthook(exc_type, value, traceback)


def _threading_excepthook(args: threading.ExceptHookArgs) -> None:
    session = _session
    assert session is not None, "the hook is only installed by setup()"
    # No message box: the game keeps running, so it could open behind a
    # fullscreen window and block this thread where nobody sees it.
    try:
        if not issubclass(args.exc_type, SystemExit):  # Python ignores it too
            value = args.exc_value
            if value is None:
                value = args.exc_type()
            name = "?" if args.thread is None else args.thread.name
            _log_crash(
                f"Uncaught exception in thread {name}",
                args.exc_type,
                value,
                args.exc_traceback,
            )
    finally:
        session.threading_excepthook(args)


def _reset() -> None:
    """Undoes `setup()`, for the tests."""
    global _session
    if _session is None:
        return
    sys.excepthook = _session.excepthook
    threading.excepthook = _session.threading_excepthook
    faulthandler.disable()
    root = logging.getLogger()
    for handler in _session.handlers:
        root.removeHandler(handler)
        handler.close()
    root.setLevel(_session.root_level)
    logger.setLevel(logging.NOTSET)
    _session = None
