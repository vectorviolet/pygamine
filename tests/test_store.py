"""pygamine.devtools.store, store_drift and store_testing, against a tiny sample game.

The shared checks every game runs (`StoreChecks`, `StoreDriftChecks`) run here too, on the
sample, so a change to the tools or the checks is caught in pygamine before a game bumps.
No network: the drift tool's download is injected.
"""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

import pytest

from pygamine.devtools import store, store_drift
from pygamine.devtools.store import StoreConfig
from pygamine.devtools.store_testing import (
    MUTATIONS,
    StoreChecks,
    StoreDriftChecks,
    store_page_html,
)

STORE_YAML = """\
title: Tiny
slug: tiny
itch_user: someone
url: https://someone.itch.io/tiny
repo: https://github.com/example/tiny
author: {name: Someone, url: https://example.com/someone}
tagline: A tiny game for the tests.
classification: Games
kind: HTML
release_status: Released
platforms: [Windows, Web]
genre: [Puzzle]
tags: ["2D", Casual]
languages: {en: English, tr: Turkish}
inputs: [Mouse]
pricing: free
uploads:
  - {file: tiny-windows.zip, channel: windows, executable_for: [Windows]}
  - {file: tiny-web.zip, channel: html5, kind: Browser, executable_for: []}
github_release_files:
  - {file: tiny-setup.exe, note: the installer}
browser_embed: {width: 960, height: 540, fullscreen_button: true, mobile_friendly: false, note: Mouse only.}
ai_disclosure:
  uses_ai: true
  kinds: [Graphics, Text & Dialog]
  kinds_note: Made with help.
  statement: Some art is generated.
app_store_links: none
custom_noun: leave blank
trailer: none
install_instructions: |
  Unzip and run. Version {{version}}.
community: {comments: true, discussion_board: false, note: Comments only.}
visibility: Draft
media:
  cover: cover.png
  banner: null
  banner_preview: null
  icon: icon.png
  social_preview: social.png
  preview_gif: preview.gif
  screenshots: [s1.png, s2.png, s3.png]
theme:
  bg: "#112233"
  bg2: "#223344"
  text: "#334455"
  link: "#445566"
  font: Mono
  text_size: Large
  screenshots_layout: Auto
  banner_align: Center
  background_image: none
description:
  - heading: Tiny {{version}}
    blocks:
      - p: "A **tiny** game by [{{author.name}}]({{author.url}}) with `code`."
      - image: {src: https://example.com/preview.gif, alt: A preview}
  - heading: Play
    blocks:
      - ul: [One, Two]
"""

RELEASE_YML = """\
name: Release
on: {push: {tags: ["v*"]}}
jobs:
  publish:
    runs-on: ubuntu-latest
    steps:
      - run: echo tiny-setup.exe
      - env: {ITCH_USER: someone, ITCH_GAME: tiny, CHANNEL: windows}
        run: butler push
      - env: {ITCH_USER: someone, ITCH_GAME: tiny, CHANNEL: html5}
        run: butler push
"""


NO_AI = """\
ai_disclosure:
  uses_ai: false
  kinds: []
  kinds_note: No AI.
  statement: None.
"""


def make_game(
    root: Path, *, uses_ai: bool = True, store_dir: str = "docs/store"
) -> StoreConfig:
    """A tiny game repo whose generated store files are current."""
    yaml_text = STORE_YAML
    if not uses_ai:
        yaml_text = re.sub(
            r"ai_disclosure:\n(?:  .*\n)+", lambda m: NO_AI, yaml_text, count=1
        )
        assert yaml_text != STORE_YAML
    files = {
        "pyproject.toml": '[project]\nname = "tiny"\nversion = "1.2.3"\n',
        f"{store_dir}/store.yaml": yaml_text,
        ".github/workflows/release.yml": RELEASE_YML,
        "config/lang/en.yaml": "{}\n",
        "config/lang/tr.yaml": "{}\n",
        **{
            name: "x"
            for name in (
                "cover.png",
                "icon.png",
                "social.png",
                "preview.gif",
                "s1.png",
                "s2.png",
                "s3.png",
            )
        },
    }
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    config = StoreConfig(root=root, store_dir=Path(store_dir))
    assert store.main(["gen"], config=config) == 0
    return config


class TestSharedStoreChecks(StoreChecks):
    @pytest.fixture
    def store_config(self, tmp_path: Path) -> StoreConfig:
        return make_game(tmp_path / "game")


class TestSharedStoreDriftChecks(StoreDriftChecks):
    @pytest.fixture
    def store_config(self, tmp_path: Path) -> StoreConfig:
        return make_game(tmp_path / "game")


class TestSharedStoreChecksWithoutAi(StoreChecks):
    @pytest.fixture
    def store_config(self, tmp_path: Path) -> StoreConfig:
        return make_game(tmp_path / "game", uses_ai=False)


class TestSharedStoreDriftChecksWithoutAi(StoreDriftChecks):
    @pytest.fixture
    def store_config(self, tmp_path: Path) -> StoreConfig:
        return make_game(tmp_path / "game", uses_ai=False)


@pytest.fixture
def game(tmp_path: Path) -> StoreConfig:
    return make_game(tmp_path / "game")


def test_gen_writes_the_files_and_names_them(
    game: StoreConfig, capsys: pytest.CaptureFixture
) -> None:
    game.description.unlink()
    game.checklist.unlink()
    assert store.main(["gen"], config=game) == 0
    out = capsys.readouterr().out
    assert "wrote docs/store/description.html" in out
    assert "wrote docs/store/CHECKLIST.md" in out
    assert "<h2>Tiny 1.2.3</h2>" in game.description.read_text(encoding="utf-8")
    assert "(as of 1.2.3)" in game.checklist.read_text(encoding="utf-8")


def test_the_generator_name_is_the_configs(game: StoreConfig) -> None:
    config = replace(game, generator="tools/store.py")
    text = store.render_checklist(store.load_store(config), config)
    assert "Generated by tools/store.py from docs/store/store.yaml" in text
    assert "run `uv run python tools/store.py`" in text


def test_the_command_line_defaults_to_the_current_folder(
    game: StoreConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(game.root)
    assert store.main(["check"]) == 0
    assert store.main(["--root", str(game.root), "check"]) == 0
    game.description.write_text("old\n", encoding="utf-8")
    assert store.main(["check"]) == 1


def test_invalid_store_yaml_stops_gen_and_check(
    game: StoreConfig, capsys: pytest.CaptureFixture
) -> None:
    game.store_yaml.write_text(
        game.store_yaml.read_text(encoding="utf-8").replace("slug: tiny", "slug: no"),
        encoding="utf-8",
    )
    before = game.description.read_text(encoding="utf-8")
    assert store.main(["gen"], config=game) == 1
    assert "disagrees with the repo" in capsys.readouterr().err
    assert game.description.read_text(encoding="utf-8") == before


def test_a_languages_list_replaces_the_folder(game: StoreConfig) -> None:
    data = store.load_store(game)
    assert store.validate(data, game) == []
    wrong = replace(game, languages=("en",))
    problems = store.validate(data, wrong)
    assert any("the game has ['en']" in p for p in problems)
    # No folder and no list: nothing to compare with.
    assert store.known_languages(replace(game, lang_dir=Path("missing"))) is None
    assert store.known_languages(replace(game, lang_dir=None)) is None


def test_a_language_folder_mismatch_names_the_folder(game: StoreConfig) -> None:
    (game.root / "config" / "lang" / "de.yaml").write_text("{}\n", encoding="utf-8")
    problems = store.validate(store.load_store(game), game)
    assert any("config/lang/ has ['de', 'en', 'tr']" in p for p in problems)


def test_the_drift_tool_reports_a_differing_page_through_the_cli(
    game: StoreConfig, tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    from pygamine.devtools.store_testing import store_page_html

    data = store.load_store(game)
    page = store_page_html(data, "1.2.3").replace("Casual", "Cozy")
    report = tmp_path / "report.md"
    code = store.main(
        ["drift", "--report", str(report)], config=game, fetch=lambda url: page
    )
    assert code == 1
    assert "**tags**" in report.read_text(encoding="utf-8")


def test_drift_download_has_a_user_agent_and_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = {}

    class Response:
        def __enter__(self) -> Response:
            return self

        def __exit__(self, *exc: object) -> None:
            return None

        @staticmethod
        def read() -> bytes:
            return "päge".encode()

    def fake_urlopen(request, timeout):  # noqa: ANN001, ANN202
        seen["agent"] = request.get_header("User-agent")
        seen["timeout"] = timeout
        seen["url"] = request.full_url
        return Response()

    monkeypatch.setattr(store_drift.urllib.request, "urlopen", fake_urlopen)
    assert store_drift.fetch_page("https://x.test/") == "päge"
    assert seen == {
        "agent": store_drift.USER_AGENT,
        "timeout": 30,
        "url": "https://x.test/",
    }


def test_gen_creates_a_missing_output_folder(game: StoreConfig, tmp_path: Path) -> None:
    config = replace(game, output_dir=tmp_path / "not" / "yet")
    assert store.main(["gen"], config=config) == 0
    assert (tmp_path / "not" / "yet" / "CHECKLIST.md").is_file()
    assert store.main(["check"], config=config) == 0


def test_the_command_line_rejects_root_and_lang_dir_with_a_script_config(
    game: StoreConfig, capsys: pytest.CaptureFixture
) -> None:
    for extra in (["--root", str(game.root)], ["--lang-dir", "lang"]):
        with pytest.raises(SystemExit) as exit_info:
            store.main([*extra, "check"], config=game)
        assert exit_info.value.code == 2
        assert "passes its config" in capsys.readouterr().err


def test_the_drift_report_names_the_configured_store_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    config = make_game(tmp_path / "game", store_dir="site/store")
    data = store.load_store(config)
    page = store_page_html(data, "1.2.3").replace("Casual", "Cozy")
    assert store.main(["drift"], config=config, fetch=lambda url: page) == 1
    out = capsys.readouterr().out
    assert "`site/store/store.yaml`" in out
    assert "`site/store/description.html`" in out
    assert "`site/store/CHECKLIST.md`" in out
    assert "docs/store" not in out
    text = page.replace("<li>One</li>", "<li>Uno</li>")
    assert store.main(["drift"], config=config, fetch=lambda url: text) == 1
    assert "(paste site/store/description.html)" in capsys.readouterr().out


def test_the_placeholder_mutation_finds_a_p_block_anywhere(game: StoreConfig) -> None:
    data = store.load_store(game)
    data["description"][0]["blocks"].reverse()  # the image comes first
    assert "p" not in data["description"][0]["blocks"][0]
    mutate, expected = next(m for m in MUTATIONS if m[1] == "nope.value")
    mutate(data)
    assert any(expected in p for p in store.validate(data, game))


def test_the_sample_page_escapes_what_it_embeds(game: StoreConfig) -> None:
    data = store.load_store(game)
    data["title"] = "Tom & <Jerry>"
    data["tagline"] = 'Say "hi" & <leave>'
    data["ai_disclosure"]["statement"] = "a < b & c"
    got = store_drift.parse_page(store_page_html(data, "1.2.3"))
    assert got["title"] == "Tom & <Jerry>"
    assert got["tagline"] == 'Say "hi" & <leave>'
    assert got["ai_statement"] == "a < b & c"
    assert (
        store_drift.compare(
            store_drift.expected(data, "1.2.3"), got, "docs/store/description.html"
        )
        == []
    )


ANDROID_YML = """\
name: android
on: {workflow_call: {}}
jobs:
  publish:
    runs-on: ubuntu-latest
    steps:
      - env: {ITCH_USER: someone, ITCH_GAME: tiny, CHANNEL: android}
        run: butler push tiny.apk
"""
CALL_ANDROID = """\
  android:
    uses: ./.github/workflows/android.yml
"""


def _with_android(game: StoreConfig, *, write_called: bool = True) -> StoreConfig:
    """The sample game with an Android job that release.yml calls, as Standoff has."""
    workflows = game.root / ".github" / "workflows"
    release = workflows / "release.yml"
    release.write_text(
        release.read_text(encoding="utf-8") + CALL_ANDROID, encoding="utf-8"
    )
    if write_called:
        (workflows / "android.yml").write_text(ANDROID_YML, encoding="utf-8")
    data = store.load_store(game)
    path = game.store_yaml
    text = path.read_text(encoding="utf-8")
    text = text.replace(
        "platforms: [Windows, Web]", "platforms: [Windows, Web, Android]"
    )
    text = text.replace(
        "uploads:\n",
        "uploads:\n  - file: tiny.apk\n    channel: android\n    executable_for: [Android]\n",
        1,
    )
    assert text != path.read_text(encoding="utf-8")
    assert "uploads" in data
    path.write_text(text, encoding="utf-8")
    return game


def test_android_is_the_android_platform() -> None:
    assert store.CHANNEL_PLATFORMS["android"] == "Android"


def test_a_called_workflows_butler_channel_is_found(game: StoreConfig) -> None:
    channels, games, text = store.release_channels(
        game.root / game.release_workflow, game.root
    )
    assert channels == {"windows", "html5"}
    _with_android(game)
    channels, games, text = store.release_channels(
        game.root / game.release_workflow, game.root
    )
    assert channels == {"windows", "html5", "android"}
    assert games == {("someone", "tiny")}
    assert "tiny.apk" in text


def test_android_passes_gen_check_and_drift(game: StoreConfig) -> None:
    _with_android(game)
    assert store.validate(store.load_store(game), game) == []
    assert store.main(["gen"], config=game) == 0
    assert store.main(["check"], config=game) == 0
    page = store_page_html(store.load_store(game), "1.2.3")
    assert "Android" in page
    assert store.main(["drift"], config=game, fetch=lambda url: page) == 0
    assert (
        store.main(
            ["drift"],
            config=game,
            fetch=lambda url: page.replace("Android", "Windows", 1),
        )
        == 1
    )


def test_a_called_channel_missing_from_store_yaml_is_a_problem(
    game: StoreConfig,
) -> None:
    _with_android(game)
    data = store.load_store(game)
    data["uploads"] = [u for u in data["uploads"] if u["channel"] != "android"]
    problems = store.validate(data, game)
    assert any("differ from release.yml's butler channels" in p for p in problems)


def test_a_missing_called_workflow_is_a_clear_error(
    game: StoreConfig, capsys: pytest.CaptureFixture
) -> None:
    _with_android(game, write_called=False)
    problems = store.validate(store.load_store(game), game)
    assert ".github/workflows/android.yml: workflow file not found" in problems
    with pytest.raises(
        store.StoreError, match=r"android\.yml: workflow file not found"
    ):
        store.release_channels(game.root / game.release_workflow, game.root)
    assert store.main(["check"], config=game) == 1
    assert "android.yml" in capsys.readouterr().err


def test_a_workflow_calling_itself_does_not_loop(game: StoreConfig) -> None:
    release = game.root / game.release_workflow
    release.write_text(
        release.read_text(encoding="utf-8")
        + "  again:\n    uses: ./.github/workflows/release.yml\n",
        encoding="utf-8",
    )
    channels, _, _ = store.release_channels(release, game.root)
    assert channels == {"windows", "html5"}


def test_a_single_workflow_game_is_unchanged(game: StoreConfig) -> None:
    channels, games, text = store.release_channels(
        game.root / game.release_workflow, game.root
    )
    assert channels == {"windows", "html5"}
    assert games == {("someone", "tiny")}
    assert text == RELEASE_YML
    assert store.validate(store.load_store(game), game) == []


@pytest.mark.parametrize(
    "called_text", ["", "# placeholder only\n", "jobs:\n", "jobs:\n  build:\n"]
)
def test_an_empty_called_workflow_is_a_problem_not_a_crash(
    game: StoreConfig, called_text: str
) -> None:
    _with_android(game)
    (game.root / ".github/workflows/android.yml").write_text(
        called_text, encoding="utf-8"
    )
    problems = store.validate(store.load_store(game), game)
    assert problems  # android.yml has no butler channel (or is not a workflow)
    assert store.main(["check"], config=game) == 1
