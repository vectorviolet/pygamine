"""The reusable store-drift workflow only runs when a game calls it."""

from __future__ import annotations

from pathlib import Path

import yaml

from pygamine.devtools import store

WORKFLOW = Path(__file__).resolve().parent.parent / ".github/workflows/store-drift.yml"


def _load() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def test_it_is_only_callable_and_never_runs_on_pygamines_own_events():
    triggers = _load()[True]  # YAML 1.1 reads the key `on` as True
    assert set(triggers) == {"workflow_call"}


def test_the_pygamine_ref_is_required_so_a_game_pins_it():
    inputs = _load()[True]["workflow_call"]["inputs"]
    assert inputs["pygamine-ref"]["required"] is True
    assert set(inputs) == {"pygamine-ref", "script", "issue-title", "issue-label"}


def test_the_job_runs_the_module_that_exists():
    steps = _load()["jobs"]["drift"]["steps"]
    compare = next(s for s in steps if s.get("id") == "compare")
    assert "-m pygamine.devtools.store drift" in compare["run"]
    assert callable(store.main)
