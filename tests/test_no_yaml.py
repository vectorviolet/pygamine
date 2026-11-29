"""The engine imports and runs without PyYAML (a web build ships without it)."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SCRIPT = textwrap.dedent(
    """
    import sys

    sys.modules["yaml"] = None  # any `import yaml` now raises ImportError

    import pygame
    import pygamine
    from pygamine import Application

    class App(Application):
        pass

    app = App(size=(320, 240), title="No YAML", fps=0)
    app.notice.show("notice.test", "Hello without YAML")
    app._frame()
    assert app.notice_slot.text == "Hello without YAML", app.notice_slot.text
    assert app.notice_slot.opacity() > 0
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F11, mod=0))
    app._frame()
    assert app.notice_slot.text in ("Fullscreen", "Windowed", "Borderless"), (
        app.notice_slot.text
    )
    assert app.notice_slot.opacity() > 0
    print("ok")
    """
)


def test_engine_runs_a_frame_with_a_notice_without_pyyaml() -> None:
    env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy")
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    result = subprocess.run(
        [sys.executable, "-c", SCRIPT],
        capture_output=True,
        text=True,
        env=env,
        cwd=ROOT,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().endswith("ok")
