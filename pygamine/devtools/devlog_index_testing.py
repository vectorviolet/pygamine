"""The devlog index tests every game shares, as a base class for the game's own test file.

A game's `tests/test_devlog_index.py` shrinks to a config:

    from pathlib import Path

    from pygamine.devtools.devlog_index import DevlogIndexConfig
    from pygamine.devtools.devlog_index_testing import DevlogIndexChecks

    ROOT = Path(__file__).resolve().parent.parent


    class TestDevlogIndex(DevlogIndexChecks):
        config = DevlogIndexConfig(root=ROOT)

pytest collects the subclass with the inherited tests. Add the game's own tests to the
subclass. This module needs pytest, so only test code imports it.
"""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar

import pytest

from pygamine.devtools import devlog_index as index
from pygamine.devtools.devlog_index import DevlogIndexConfig


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class DevlogIndexChecks:
    """Checks that the README index tables are current, that every entry file is
    indexed, and that the generator reads entries as documented. Set `config` in the
    subclass."""

    config: ClassVar[DevlogIndexConfig]

    @pytest.fixture
    def index_config(self) -> DevlogIndexConfig:
        return self.config

    def test_readme_tables_are_generated_from_the_entries(
        self, index_config: DevlogIndexConfig
    ) -> None:
        for readme, table in index.targets(index_config):
            text = readme.read_text(encoding="utf-8")
            name = readme.relative_to(index_config.root).as_posix()
            assert (
                index.updated_readme(text, table, begin=index_config.begin) == text
            ), f"{name} is out of date: run {index_config.run_hint}"

    def test_check_passes_on_the_game(self, index_config: DevlogIndexConfig) -> None:
        assert index.main(["check"], config=index_config) == 0

    def test_every_entry_file_is_indexed(self, index_config: DevlogIndexConfig) -> None:
        for folder, entries in (
            (index_config.devlog, index.devlog_entries(index_config.devlog)),
            (index_config.decisions, index.adr_entries(index_config.decisions)),
        ):
            assert entries, f"no entries in {folder.name}"
            names = {p.name for p in folder.glob("*.md") if p.name != "README.md"}
            assert {e.path.name for e in entries} == names, folder.name

    def test_devlog_entry_reads_title_area_and_date(self, tmp_path: Path) -> None:
        _write(
            tmp_path / "2026-01-02-b.md",
            "# Second\n<!-- index | refs: #2 -->\n\n"
            "**Date:** x · **Area:** UI, bug · **Issue:** #2\n",
        )
        _write(
            tmp_path / "2026-01-02-a.md",
            "# First\n"
            "<!-- index | refs: #1, PR #3 | area: Audio | title: Override -->\n",
        )
        _write(
            tmp_path / "2026-01-01-z.md",
            "# Zed\n<!-- index | refs: #9 -->\n**Area:** Tooling\n",
        )
        _write(tmp_path / "README.md", "# Not an entry\n")
        table = index.render_devlog(index.devlog_entries(tmp_path))
        assert table.splitlines()[2:] == [
            "| 2026-01-01 | [Zed](2026-01-01-z.md) | Tooling | #9 |",
            "| 2026-01-02 | [Override](2026-01-02-a.md) | Audio | #1, PR #3 |",
            "| 2026-01-02 | [Second](2026-01-02-b.md) | UI, bug | #2 |",
        ]

    def test_adr_reads_number_title_status_and_date(self, tmp_path: Path) -> None:
        _write(
            tmp_path / "0002-b.md",
            "# 0002. Two\n<!-- index | refs: #5 -->\n\n"
            "- **Status:** Accepted (see PR #6)\n- **Date:** 2026-02-03\n",
        )
        _write(
            tmp_path / "0001-a.md",
            "# 0001. One\n<!-- index | refs: #4 | status: Superseded by 0002 -->\n\n"
            "- **Status:** Accepted\n- **Date:** 2026-02-01\n",
        )
        table = index.render_adrs(index.adr_entries(tmp_path))
        assert table.splitlines()[2:] == [
            "| [0001](0001-a.md) | One | Superseded by 0002 | 2026-02-01 | #4 |",
            "| [0002](0002-b.md) | Two | Accepted | 2026-02-03 | #5 |",
        ]

    def test_missing_metadata_names_the_file(self, tmp_path: Path) -> None:
        _write(tmp_path / "2026-01-01-new.md", "# New\n\n**Area:** UI\n")
        with pytest.raises(index.EntryError, match="2026-01-01-new.md"):
            index.devlog_entries(tmp_path)

    def test_refs_are_required(self, tmp_path: Path) -> None:
        _write(
            tmp_path / "2026-01-01-new.md",
            "# New\n<!-- index | area: UI -->\n",
        )
        with pytest.raises(index.EntryError, match="refs"):
            index.devlog_entries(tmp_path)

    def test_updated_readme_replaces_only_between_markers(self) -> None:
        begin = index.begin_marker(index.MODULE_COMMAND)
        text = f"intro\n{begin}\nold\n{index.END}\noutro\n"
        assert index.updated_readme(text, "new", begin=begin) == (
            f"intro\n{begin}\nnew\n{index.END}\noutro\n"
        )

    def test_an_end_marker_in_the_intro_is_not_the_table_end(self) -> None:
        begin = index.begin_marker(index.MODULE_COMMAND)
        text = f"mentions {index.END} here\n{begin}\nold\n{index.END}\noutro\n"
        assert index.updated_readme(text, "new", begin=begin) == (
            f"mentions {index.END} here\n{begin}\nnew\n{index.END}\noutro\n"
        )

    def test_missing_markers_name_the_readme(self) -> None:
        with pytest.raises(index.EntryError, match="docs/devlog/README.md"):
            index.updated_readme(
                "no markers here\n",
                "new",
                "docs/devlog/README.md",
                begin=index.begin_marker(index.MODULE_COMMAND),
            )

    def test_gen_rewrites_a_stale_table_and_check_never_writes(
        self,
        index_config: DevlogIndexConfig,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        config = DevlogIndexConfig(root=tmp_path, generator=index_config.generator_text)
        begin = config.begin
        _write(
            config.devlog / "2026-01-01-a.md",
            "# A\n<!-- index | refs: #1 -->\n**Area:** UI\n",
        )
        _write(
            config.decisions / "0001-a.md",
            "# 0001. A\n<!-- index | refs: #1 -->\n"
            "- **Status:** Accepted\n- **Date:** 2026-01-01\n",
        )
        stale = f"intro\n{begin}\nold\n{index.END}\n"
        for folder in (config.devlog, config.decisions):
            _write(folder / "README.md", stale)
        assert index.main(["check"], config=config) == 1
        assert "out of date" in capsys.readouterr().err
        assert (config.devlog / "README.md").read_text(encoding="utf-8") == stale
        assert index.main(["gen"], config=config) == 0
        assert index.main(["check"], config=config) == 0
        assert "| [A](2026-01-01-a.md) | UI | #1 |" in (
            config.devlog / "README.md"
        ).read_text(encoding="utf-8")

    def test_gen_writes_nothing_when_one_readme_is_invalid(
        self, index_config: DevlogIndexConfig, tmp_path: Path
    ) -> None:
        config = DevlogIndexConfig(root=tmp_path, generator=index_config.generator_text)
        stale = f"intro\n{config.begin}\nold\n{index.END}\n"
        _write(config.devlog / "README.md", stale)
        _write(
            config.devlog / "2026-01-01-a.md",
            "# A\n<!-- index | refs: #1 -->\n**Area:** UI\n",
        )
        _write(config.decisions / "README.md", "no markers\n")
        assert index.main(["gen"], config=config) == 1
        assert (config.devlog / "README.md").read_text(encoding="utf-8") == stale
