# 0015. Session logs and the crash report

Status: proposed. Issue: #131.

## Context

Installed builds run without a console, so a crash on a play-tester's computer leaves nothing
behind. Games call `logging.exception(...)`, but nothing configures a handler.

## Decision

- **One call:** `pygamine.app.logs.setup(game, version)` (also `from pygamine import logs`).
  The engine has no notion of the game's name (ADR 0005), so nothing is logged to disk until a
  game calls it, and `Application` behaves as before without it.
- **Folder:** `packaged_data_dir(game, "logs")`, or `logs/` in the current folder from source.
  On the web there are no files, only the browser console.
- **Files:** one per session, named after the start time in UTC (a local clock set back would
  put a newer session before an older one), the newest 10 kept. Only files with
  that name pattern are read or deleted, since a source run's `logs/` may hold other files. A
  second session in the same second gets a `_2` suffix.
- **Handlers:** the root logger gets the file at INFO and up (its level is lowered to INFO if
  it was higher). If it had no handler, stderr gets warnings and up, as Python's last-resort
  handler did before; without a file, everything does.
- **Crashes:** `sys.excepthook` and `threading.excepthook` log the traceback and then call the
  previous hook, so the process ends as it did. On the main thread it also closes the window
  (a fullscreen one can cover the box) and shows `pygame.display.message_box`. A crashing
  thread leaves the game running: a box could open behind the game and block the thread, so it
  is only logged.
  `KeyboardInterrupt` counts as a normal end. `faulthandler` writes native crashes to the file.
- **One dialog:** a windowed PyInstaller build shows its own traceback dialog when the script
  ends with an exception, also with `disable_windowed_traceback=True` (which only hides the
  traceback). So the entry point runs through `logs.run_guarded(main)`, which calls
  `sys.excepthook` itself and exits with code 1.
- **Next start:** `Application` writes "session ended normally" after `exit()` or when its loop
  returns. If the previous log lacks that line, it shows the `notice.last_session_crashed`
  notice, or `notice.last_session_crashed_no_button` where the folder can't be opened. A box that could not be shown, or a native crash, is still reported this way.
- **Android:** files are written like from source (the current folder is the app's own
  storage); there is no button to open them.

## Consequences

- The logs can contain player names and server addresses. Nothing is uploaded.
- The header has the process ID. A previous log without the end line whose process still runs
  is another instance of the game, not a crash. Only the newest earlier log is read, and a
  process ID reused by another program hides that crash's notice.
- A game that quits without `Application.exit()` or leaving the loop (for example a bare
  `sys.exit()`) calls `logs.end_session()` first, or the next start reports a crash.
- A thread crash followed by a normal exit shows no notice on the next start.

## Rejected

- Turning logging on inside `Application`: it needs the game's name, and a crash before the
  `Application` is built would be lost.
- Only the next-start notice, without the box: the owner wants the crash shown right away.
