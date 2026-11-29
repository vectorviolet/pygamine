"""The reusable store-drift workflow only runs when a game calls it."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import yaml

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
    modules = re.findall(r"-m (\S+)", compare["run"])
    assert modules == ["pygamine.devtools.store"] * len(modules) != []
    for name in modules:
        assert importlib.util.find_spec(name) is not None


def test_the_concurrency_group_is_not_one_a_caller_would_use():
    # A caller's own group (the games used `store-drift`) is held by the calling
    # workflow; asking for the same name in the called one deadlocks.
    group = _load()["concurrency"]["group"]
    assert group != "store-drift"
    assert group.startswith("pygamine-")


def test_the_issue_title_is_not_spliced_into_the_jq_program():
    steps = _load()["jobs"]["drift"]["steps"]
    issue = next(s for s in steps if s["name"].startswith("Open, update"))
    assert '--arg title "$ISSUE_TITLE"' in issue["run"]
    assert "--jq" not in issue["run"]
