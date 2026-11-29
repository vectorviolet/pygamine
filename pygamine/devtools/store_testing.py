"""The store tests every game shares, as base classes for the game's own test files.

A game's `tests/test_store.py` and `tests/test_store_drift.py` shrink to a config and
whatever is specific to the game:

    from pathlib import Path

    from pygamine.devtools.store import StoreConfig
    from pygamine.devtools.store_testing import StoreChecks, StoreDriftChecks

    ROOT = Path(__file__).resolve().parent.parent


    class TestStore(StoreChecks):
        config = StoreConfig(root=ROOT)


    class TestStoreDrift(StoreDriftChecks):
        config = StoreConfig(root=ROOT)
        fixture = ROOT / "tests" / "fixtures" / "itch_<game>.html"  # optional

pytest collects the subclass with the inherited tests. Add the game's own tests to the
subclass (a language check against the game's own list needs no test of its own: put the
list in `StoreConfig(languages=...)`).

What stays the game's: the fixture (a saved copy of its live page) and the tests that
assert what it says, and any check on its own store.yaml values. This module needs pytest,
so only test code imports it.
"""

from __future__ import annotations

import copy
import html
import re
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any, ClassVar

import pytest

from pygamine.devtools import store, store_drift
from pygamine.devtools.store import StoreConfig

Mutation = Callable[[dict[str, Any]], object]


def _extra_tags(data: dict[str, Any]) -> None:
    data["tags"].extend(f"extra {i}" for i in range(store.MAX_TAGS))


def _repeat_genre(data: dict[str, Any]) -> None:
    data["tags"].append(str(data["genre"][0]).lower())


def _missing_cover(data: dict[str, Any]) -> None:
    data["media"]["cover"] = "docs/store/missing.png"


def _unknown_release_file(data: dict[str, Any]) -> None:
    data["github_release_files"].append({"file": "gone.exe", "note": "Not there."})


def _unknown_placeholder(data: dict[str, Any]) -> None:
    block = next(b for s in data["description"] for b in s["blocks"] if "p" in b)
    block["p"] = "{{nope.value}}"


# (what to break in store.yaml's data, a part of the message that must report it)
MUTATIONS: list[tuple[Mutation, str]] = [
    (lambda d: d.pop("tagline"), "missing key 'tagline'"),
    (_extra_tags, "itch.io allows"),
    (_repeat_genre, "repeat the genre"),
    (lambda d: d["tags"].__setitem__(0, 2048), "quoted string"),
    (_missing_cover, "does not exist"),
    (lambda d: d["platforms"].pop(0), "differ from the release workflow"),
    (lambda d: d["uploads"].pop(), "differ from release.yml"),
    (_unknown_release_file, "not in release.yml"),
    (lambda d: d["theme"].__setitem__("bg", "blue"), "not a #RRGGBB"),
    (lambda d: d.__setitem__("slug", "other"), "release.yml"),
    (_unknown_placeholder, "nope.value"),
]


class StoreChecks:
    """Checks that store.yaml is valid, the generated files are current, and the
    generator catches what disagrees with the repo. Set `config` in the subclass."""

    config: ClassVar[StoreConfig]

    @pytest.fixture
    def store_config(self) -> StoreConfig:
        return self.config

    @pytest.fixture
    def data(self, store_config: StoreConfig) -> dict[str, Any]:
        return store.load_store(store_config)

    def test_store_yaml_is_valid(
        self, data: dict[str, Any], store_config: StoreConfig
    ) -> None:
        assert store.validate(data, store_config) == []

    def test_generated_files_are_up_to_date(self, store_config: StoreConfig) -> None:
        assert store.main(["check"], config=store_config) == 0, (
            f"run {store_config.generator}"
        )

    def test_check_mode_fails_on_a_stale_file_and_never_writes(
        self, store_config: StoreConfig, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        stale = tmp_path / "description.html"
        stale.write_text("old\n", encoding="utf-8")
        config = replace(store_config, output_dir=tmp_path)
        assert store.main(["check"], config=config) == 1
        assert "out of date" in capsys.readouterr().err
        assert stale.read_text(encoding="utf-8") == "old\n"
        assert not (tmp_path / "CHECKLIST.md").exists()

    def test_gen_mode_rewrites_a_stale_file(
        self, data: dict[str, Any], store_config: StoreConfig, tmp_path: Path
    ) -> None:
        target = tmp_path / "description.html"
        target.write_text("old\n", encoding="utf-8")
        config = replace(store_config, output_dir=tmp_path)
        assert store.main(["gen"], config=config) == 0
        assert target.read_text(encoding="utf-8") == store.render_description(
            data, store.project_version(config)
        )
        assert store.main(["check"], config=config) == 0

    def test_description_uses_only_the_allowed_html(
        self, data: dict[str, Any], store_config: StoreConfig
    ) -> None:
        text = store.render_description(data, store.project_version(store_config))
        tags = set(re.findall(r"</?([a-z0-9]+)", text))
        assert tags <= {"h2", "p", "ul", "li", "a", "strong", "code", "img"}
        assert text.count("<img") == 1
        assert "style=" not in text

    def test_inline_markup_and_placeholders(self, data: dict[str, Any]) -> None:
        html = store.inline_html(
            "**Bold** `a<b` [link](https://x.test/?a=1&b=2) {{author.name}}",
            data,
            "1.2.3",
        )
        assert html == (
            "<strong>Bold</strong> <code>a&lt;b</code> "
            '<a href="https://x.test/?a=1&amp;b=2">link</a> ' + data["author"]["name"]
        )

    def test_release_status_follows_the_project_version(
        self, data: dict[str, Any], store_config: StoreConfig
    ) -> None:
        version = store.project_version(store_config)
        assert f"(as of {version})" in store.render_checklist(data, store_config)

    @pytest.mark.parametrize(("mutate", "expected"), MUTATIONS)
    def test_validate_reports_mismatches(
        self,
        data: dict[str, Any],
        store_config: StoreConfig,
        mutate: Mutation,
        expected: str,
    ) -> None:
        data = copy.deepcopy(data)
        mutate(data)
        assert any(expected in p for p in store.validate(data, store_config))

    def test_languages_are_cross_checked_when_the_game_has_a_source(
        self, data: dict[str, Any], store_config: StoreConfig
    ) -> None:
        if store.known_languages(store_config) is None:
            pytest.skip("this game has no language folder or list to compare with")
        data = copy.deepcopy(data)
        data["languages"]["zz"] = "Zzz"
        assert any("languages:" in p for p in store.validate(data, store_config))

    def test_languages_are_not_checked_without_a_source(
        self, data: dict[str, Any], store_config: StoreConfig
    ) -> None:
        config = replace(store_config, lang_dir=None, languages=None)
        data = copy.deepcopy(data)
        data["languages"]["zz"] = "Zzz"
        assert not any("languages:" in p for p in store.validate(data, config))

    def test_a_newer_tag_than_the_version_is_an_error(
        self,
        data: dict[str, Any],
        store_config: StoreConfig,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(store, "latest_tag", lambda root: "v99.0.0")
        assert any(
            "newer than pyproject" in p for p in store.validate(data, store_config)
        )

    def test_a_prerelease_version_is_a_problem_not_a_traceback(
        self,
        data: dict[str, Any],
        store_config: StoreConfig,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(store, "project_version", lambda config: "1.2.0.dev0")
        problems = store.validate(data, store_config)
        assert any("1.2.0.dev0" in p and "X.Y.Z" in p for p in problems)

    def test_table_cells_escape_pipes(
        self, data: dict[str, Any], store_config: StoreConfig
    ) -> None:
        data = copy.deepcopy(data)
        data["uploads"][-1]["kind"] = "a | b"
        data["theme"]["font"] = "Mono | Bold"
        text = store.render_checklist(data, store_config)
        assert r"a \| b" in text
        assert r"Mono \| Bold" in text

    def test_a_game_without_a_banner_is_valid_and_the_checklist_says_none(
        self, data: dict[str, Any], store_config: StoreConfig
    ) -> None:
        data = copy.deepcopy(data)
        data["media"]["banner"] = None
        data["media"]["banner_preview"] = None
        assert store.validate(data, store_config) == []
        text = store.render_checklist(data, store_config)
        assert "| Banner | none |" in text
        assert "| Images | Banner | none |" in text

    def test_no_github_release_files_is_valid_and_leaves_out_the_note(
        self, data: dict[str, Any], store_config: StoreConfig
    ) -> None:
        data = copy.deepcopy(data)
        data["github_release_files"] = []
        assert store.validate(data, store_config) == []
        text = store.render_checklist(data, store_config)
        assert "Only on the [GitHub release]" not in text


def store_page_html(data: dict[str, Any], version: str) -> str:
    """The public page as itch.io would show store.yaml's facts: the info table rows
    and the description (the shape `store_drift.parse_page` reads)."""
    ai = data["ai_disclosure"]

    def links(items: Any) -> str:
        return "".join(f"<a>{item}</a>" for item in items)

    rows = {
        "Status": links([data["release_status"]]),
        "Platforms": links(
            store_drift.PLATFORM_LABELS.get(p, p) for p in data["platforms"]
        ),
        "Genre": links(data["genre"]),
        "Tags": links(data["tags"]),
    }
    if ai["uses_ai"]:
        kinds = [
            "AI Assisted",
            *(store_drift.AI_KIND_LABELS.get(k, k) for k in ai["kinds"]),
        ]
        rows["AI Disclosure"] = (
            links(kinds)
            + '<div class="ai_disclosure_statement">'
            + html.escape(str(ai["statement"]), quote=False)
            + "</div>"
        )
    table = "".join(
        f"<tr><td>{name}</td><td>{value}</td></tr>" for name, value in rows.items()
    )
    return (
        '<meta name="description" content="'
        + html.escape(str(data["tagline"]), quote=True)
        + '">'
        + '<h1 itemprop="name">'
        + html.escape(str(data["title"]), quote=False)
        + f"</h1><table>{table}</table>"
        '<div class="formatted_description user_formatted">'
        f"{store.render_description(data, version)}</div>"
    )


DESCRIPTION = "docs/store/description.html"

# What a layout change looks like: each row label (or the statement's class) renamed.
RENAMES = {
    "<td>Status</td>": "<td>State</td>",
    "<td>Platforms</td>": "<td>Systems</td>",
    "<td>Genre</td>": "<td>Kind</td>",
    "<td>Tags</td>": "<td>Labels</td>",
    "<td>AI Disclosure</td>": "<td>AI</td>",
    'class="ai_disclosure_statement"': 'class="renamed"',
}


class StoreDriftChecks:
    """Checks that the drift tool reads a page's facts and reports per field where
    store.yaml differs. Set `config` in the subclass; `fixture` (a saved copy of the
    game's live page) is optional and makes the layout checks use the real page."""

    config: ClassVar[StoreConfig]
    fixture: ClassVar[Path | None] = None

    @pytest.fixture
    def store_config(self) -> StoreConfig:
        return self.config

    @pytest.fixture
    def data(self, store_config: StoreConfig) -> dict[str, Any]:
        return store.load_store(store_config)

    @pytest.fixture
    def version(self, store_config: StoreConfig) -> str:
        return store.project_version(store_config)

    @pytest.fixture
    def uses_ai(self, data: dict[str, Any]) -> bool:
        return bool(data["ai_disclosure"]["uses_ai"])

    @pytest.fixture
    def page_text(self, data: dict[str, Any], version: str) -> str:
        if self.fixture is not None:
            return self.fixture.read_text(encoding="utf-8")
        return store_page_html(data, version)

    def test_the_saved_page_parses(self, data: dict[str, Any]) -> None:
        if self.fixture is None:
            pytest.skip("no saved page")
        page = store_drift.parse_page(
            self.fixture.read_text(encoding="utf-8"), data["ai_disclosure"]["uses_ai"]
        )
        assert page["title"]

    def test_equal_facts_have_no_differences(
        self, data: dict[str, Any], version: str
    ) -> None:
        want = store_drift.expected(data, version)
        assert store_drift.compare(want, copy.deepcopy(want), DESCRIPTION) == []

    def test_each_changed_field_is_reported(
        self, data: dict[str, Any], version: str
    ) -> None:
        got = store_drift.expected(data, version)
        got["tagline"] = "Something else."
        got["tags"] = ["not a tag of the game"]
        lines = store_drift.compare(
            store_drift.expected(data, version), got, DESCRIPTION
        )
        assert [line.split("**")[1] for line in lines] == ["tagline", "tags"]

    def test_a_page_built_from_the_yaml_matches(
        self,
        data: dict[str, Any],
        store_config: StoreConfig,
        version: str,
        tmp_path: Path,
    ) -> None:
        saved = tmp_path / "page.html"
        saved.write_text(store_page_html(data, version), encoding="utf-8")
        report = tmp_path / "report.md"
        assert store_drift.main(store_config, html=saved, report_path=report) == 0
        assert "matches" in report.read_text(encoding="utf-8")

    def test_the_download_is_injectable_and_gets_the_pages_url(
        self, data: dict[str, Any], store_config: StoreConfig, version: str
    ) -> None:
        asked: list[str] = []

        def fetch(url: str) -> str:
            asked.append(url)
            return store_page_html(data, version)

        assert store.main(["drift"], config=store_config, fetch=fetch) == 0
        assert asked == [data["url"]]

    def test_exit_codes(
        self,
        data: dict[str, Any],
        store_config: StoreConfig,
        version: str,
        tmp_path: Path,
        capsys: pytest.CaptureFixture,
    ) -> None:
        changed = tmp_path / "changed.html"
        changed.write_text(
            store_page_html(data, version).replace(data["tagline"], "Something else."),
            encoding="utf-8",
        )
        report = tmp_path / "report.md"
        assert store_drift.main(store_config, html=changed, report_path=report) == 1
        assert "**tagline**" in report.read_text(encoding="utf-8")
        assert store_drift.main(store_config, html=tmp_path / "missing.html") == 2
        broken = tmp_path / "broken.html"
        broken.write_text("<html><body>nothing here</body></html>", encoding="utf-8")
        assert store_drift.main(store_config, html=broken) == 2
        assert "layout" in capsys.readouterr().err

    @pytest.mark.parametrize("old", RENAMES)
    def test_a_missing_info_row_is_a_parse_error_not_drift(
        self, page_text: str, uses_ai: bool, old: str
    ) -> None:
        if old not in page_text:
            pytest.skip("the game's page has no such row (it uses no AI)")
        with pytest.raises(store_drift.PageError, match="layout change"):
            store_drift.parse_page(page_text.replace(old, RENAMES[old], 1), uses_ai)

    def test_ai_rows_are_optional_when_the_game_uses_no_ai(
        self, page_text: str
    ) -> None:
        text = page_text.replace("<td>AI Disclosure</td>", "<td>AI</td>")
        assert store_drift.parse_page(text, uses_ai=False)["ai_kinds"] == []

    def test_a_stray_end_tag_does_not_drop_the_rest(
        self, page_text: str, uses_ai: bool
    ) -> None:
        stray = page_text.replace("<h2>", "</span></p><h2>", 1)
        assert stray != page_text
        assert store_drift.parse_page(stray, uses_ai) == store_drift.parse_page(
            page_text, uses_ai
        )

    @pytest.mark.parametrize(
        "error", [UnicodeDecodeError("utf-8", b"x", 0, 1, "bad"), ZeroDivisionError()]
    )
    def test_any_unexpected_error_exits_2(
        self,
        store_config: StoreConfig,
        error: Exception,
        capsys: pytest.CaptureFixture,
    ) -> None:
        def boom(url: str) -> str:
            raise error

        assert store_drift.main(store_config, fetch=boom) == 2
        assert "could not" in capsys.readouterr().err
