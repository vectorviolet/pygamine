"""Render the itch.io page's description and checklist from docs/store/store.yaml.

    python -m pygamine.devtools.store gen     # rewrite the generated files
    python -m pygamine.devtools.store check   # exit 1 if one is out of date
    python -m pygamine.devtools.store drift   # compare the public page (store_drift)

Run from the game's repo root (or pass `--root`). A game that needs a setting other than
the defaults keeps a small `scripts/gen_store.py`: a `StoreConfig` and
`raise SystemExit(main(config=CONFIG))`.

itch.io has no API for editing a game page, so the owner pastes the output by hand:

- docs/store/description.html: the description, in the HTML subset itch.io phones read
  well (headings, paragraphs, lists, links, strong, code, one image).
- docs/store/CHECKLIST.md: every edit-page field and the value to set.

The tool also cross-checks the facts the repo already knows and fails with a message
per mismatch: the version (pyproject.toml, and the latest git tag when tags are
present), the release workflow's butler channels and itch.io game (also from the workflows it
calls with `uses: ./.github/workflows/x.yml`), the languages
(config/lang/, or the list the config names), and that every listed file exists. It is
game-agnostic: the game's values live only in store.yaml (and in the repo conventions
`StoreConfig` names: pyproject.toml, release.yml, config/lang/). The game's
tests/test_store.py runs the checks in CI (`pygamine.devtools.store_testing`); see
ADR 0009.
"""

from __future__ import annotations

import argparse
import html
import re
import subprocess
import sys
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import yaml

MAX_TAGS = 10
# The platform each butler channel makes (itch.io's channel naming conventions).
CHANNEL_PLATFORMS = {
    "windows": "Windows",
    "linux": "Linux",
    "osx": "macOS",
    "html5": "Web",
    "android": "Android",
}
REQUIRED_KEYS = (
    "title",
    "slug",
    "itch_user",
    "url",
    "repo",
    "author",
    "tagline",
    "classification",
    "kind",
    "release_status",
    "platforms",
    "genre",
    "tags",
    "languages",
    "inputs",
    "pricing",
    "uploads",
    "github_release_files",
    "browser_embed",
    "ai_disclosure",
    "app_store_links",
    "custom_noun",
    "trailer",
    "install_instructions",
    "community",
    "visibility",
    "media",
    "theme",
    "description",
)
VERSION = re.compile(r"v?(\d+)\.(\d+)\.(\d+)")
HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
PLACEHOLDER = re.compile(r"\{\{([\w.]+)\}\}")
INLINE = re.compile(r"\*\*(.+?)\*\*|`(.+?)`|\[(.+?)\]\((.+?)\)")


class StoreError(ValueError):
    """store.yaml is invalid or disagrees with the repo."""


@dataclass(frozen=True)
class StoreConfig:
    """Where a game keeps what the store tools read. The defaults are the layout every
    game uses today; a game changes only what differs."""

    root: Path
    """The game's repo root; every other path is relative to it (unless absolute)."""
    store_dir: Path = Path("docs/store")
    """Holds store.yaml, and the generated files unless `output_dir` says otherwise."""
    output_dir: Path | None = None
    """Where description.html and CHECKLIST.md go; `None` means `store_dir`."""
    release_workflow: Path = Path(".github/workflows/release.yml")
    pyproject: Path = Path("pyproject.toml")
    lang_dir: Path | None = Path("config/lang")
    """A folder with one `<code>.yaml` per language, compared with store.yaml's
    `languages`. `None`, or a folder that doesn't exist, skips the check."""
    languages: tuple[str, ...] | None = None
    """The game's language codes, when they don't come from a folder (Logic Games:
    `i18n.LANGUAGES`). Replaces the `lang_dir` check."""
    generator: str = "scripts/gen_store.py"
    """The script a person runs to regenerate; named in CHECKLIST.md and the stale-file
    message. A game without its own script points this at its own wording."""

    @property
    def store_yaml(self) -> Path:
        return self.root / self.store_dir / "store.yaml"

    @property
    def description(self) -> Path:
        return self.root / (self.output_dir or self.store_dir) / "description.html"

    @property
    def checklist(self) -> Path:
        return self.root / (self.output_dir or self.store_dir) / "CHECKLIST.md"


def load_store(config: StoreConfig) -> dict[str, Any]:
    path = config.store_yaml
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise StoreError(f"{path.name}: expected a mapping at the top level")
    return data


def project_version(config: StoreConfig) -> str:
    pyproject = tomllib.loads(
        (config.root / config.pyproject).read_text(encoding="utf-8")
    )
    return str(pyproject["project"]["version"])


def latest_tag(root: Path) -> str | None:
    """The newest `vX.Y.Z` tag, or None when git or its tags are unavailable (a CI checkout)."""
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "tag", "--list", "v[0-9]*"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    tags = [t for t in out.split() if re.fullmatch(r"v\d+\.\d+\.\d+", t)]
    if not tags:
        return None
    return max(tags, key=version_key)


def version_key(version: str) -> tuple[int, ...]:
    """(major, minor, patch) of `X.Y.Z` or `vX.Y.Z`."""
    match = VERSION.fullmatch(version)
    if match is None:
        raise StoreError(f"version '{version}' is not X.Y.Z")
    return tuple(int(part) for part in match.groups())


def release_channels(
    workflow: Path, root: Path
) -> tuple[set[str], set[tuple[str, str]], str]:
    """The butler channels, the (ITCH_USER, ITCH_GAME) pairs and the whole text of the
    release workflow and every workflow it calls.

    A job with `uses: ./.github/workflows/x.yml` calls a workflow of the same repo (found
    under `root`, followed to any depth); a game may keep its Android or deploy job there.
    Calls to other repos' workflows or actions are not followed. A called file that does
    not exist, or is empty or not a mapping, raises `StoreError` (`validate` reports it
    as a problem)."""
    channels: set[str] = set()
    games: set[tuple[str, str]] = set()
    texts: list[str] = []
    seen: set[Path] = set()
    pending = [workflow]
    while pending:
        path = pending.pop(0)
        if path in seen:
            continue
        seen.add(path)
        text, jobs = _load_workflow(path, root)
        texts.append(text)
        for job in jobs:
            called = job.get("uses")
            if isinstance(called, str) and called.startswith("./"):
                pending.append(root / called)
            for step in job.get("steps") or []:
                env = step.get("env") or {}
                if "CHANNEL" in env:
                    channels.add(str(env["CHANNEL"]))
                    games.add((str(env.get("ITCH_USER")), str(env.get("ITCH_GAME"))))
    return channels, games, "\n".join(texts)


def _load_workflow(path: Path, root: Path) -> tuple[str, list[dict[str, Any]]]:
    """A workflow file's text and its jobs (a job with no body is left out). A missing,
    empty or non-mapping file raises `StoreError` with its path."""
    name = path.relative_to(root).as_posix()
    if not path.is_file():
        raise StoreError(f"{name}: workflow file not found")
    text = path.read_text(encoding="utf-8")
    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        raise StoreError(f"{name}: not a workflow (empty or not a mapping)")
    jobs = data.get("jobs") or {}
    return text, [job for job in jobs.values() if isinstance(job, dict)]


def validate(store: dict[str, Any], config: StoreConfig) -> list[str]:
    """Every mismatch between the store data and the repo, as readable messages."""
    missing = [
        f"store.yaml: missing key '{k}'" for k in REQUIRED_KEYS if k not in store
    ]
    if missing:
        return missing
    if not all(isinstance(t, str) for t in store["tags"]):
        return ["tags: every tag must be a quoted string (a bare 2048 is a number)"]
    problems = [
        *_check_listing(store),
        *_check_files(store, config.root),
        *_check_languages(store, config),
        *_check_version(config),
        *_check_release_workflow(store, config),
        *_check_uploads(store),
    ]
    try:
        render_description(store, project_version(config))
    except StoreError as error:
        problems.append(str(error))
    return problems


def _check_listing(store: dict[str, Any]) -> list[str]:
    problems = []
    tags = store["tags"]
    if not 1 <= len(tags) <= MAX_TAGS:
        problems.append(f"tags: {len(tags)} tags, itch.io allows 1 to {MAX_TAGS}")
    if len({t.lower() for t in tags}) != len(tags):
        problems.append("tags: duplicates")
    others = {x.lower() for x in [*store["genre"], *store["platforms"]]}
    overlap = {t.lower() for t in tags} & others
    if overlap:
        problems.append(f"tags: {sorted(overlap)} repeat the genre or a platform")
    if not store["genre"]:
        problems.append("genre: empty")
    for name in ("bg", "bg2", "text", "link"):
        if not HEX_COLOR.match(str(store["theme"][name])):
            problems.append(
                f"theme.{name}: '{store['theme'][name]}' is not a #RRGGBB color"
            )
    return problems


def _check_files(store: dict[str, Any], root: Path) -> list[str]:
    media = store["media"]
    # banner and banner_preview may be null (a game without a banner).
    files = [
        v for k, v in media.items() if k != "screenshots" and v is not None
    ] + list(media["screenshots"])
    problems = [
        f"media: file '{rel}' does not exist"
        for rel in files
        if not (root / rel).is_file()
    ]
    if len(media["screenshots"]) < 3:
        problems.append(
            "media.screenshots: itch.io wants at least 3 (4 or more is better)"
        )
    return problems


def known_languages(config: StoreConfig) -> tuple[set[str], str] | None:
    """The game's language codes and where they come from, or None when there is
    nothing to cross-check (a game without translations)."""
    if config.languages is not None:
        return set(config.languages), "the game has"
    if config.lang_dir is None:
        return None
    lang_dir = config.root / config.lang_dir
    if not lang_dir.is_dir():
        return None
    codes = {p.stem for p in lang_dir.glob("*.yaml")}
    return codes, f"{config.lang_dir.as_posix()}/ has"


def _check_languages(store: dict[str, Any], config: StoreConfig) -> list[str]:
    known = known_languages(config)
    if known is None:
        return []
    codes, where = known
    if set(store["languages"]) == codes:
        return []
    return [
        f"languages: store.yaml has {sorted(store['languages'])}, "
        f"{where} {sorted(codes)}"
    ]


def _check_version(config: StoreConfig) -> list[str]:
    version = project_version(config)
    if VERSION.fullmatch(version) is None:
        return [f"version: pyproject.toml's '{version}' is not X.Y.Z"]
    tag = latest_tag(config.root)
    if tag is not None and version_key(tag) > version_key(version):
        return [f"version: latest tag {tag} is newer than pyproject.toml's {version}"]
    return []


def _check_release_workflow(store: dict[str, Any], config: StoreConfig) -> list[str]:
    problems = []
    try:
        channels, games, workflow_text = release_channels(
            config.root / config.release_workflow, config.root
        )
    except StoreError as error:
        return [str(error)]
    upload_channels = {u["channel"] for u in store["uploads"]}
    if upload_channels != channels:
        problems.append(
            f"uploads: channels {sorted(upload_channels)} differ from release.yml's "
            f"butler channels {sorted(channels)}"
        )
    unknown = channels - set(CHANNEL_PLATFORMS)
    if unknown:
        problems.append(
            f"release.yml: channel(s) {sorted(unknown)} have no platform mapping"
        )
    expected = {CHANNEL_PLATFORMS[c] for c in channels if c in CHANNEL_PLATFORMS}
    if set(store["platforms"]) != expected:
        problems.append(
            f"platforms: {sorted(store['platforms'])} differ from the release "
            f"workflow's {sorted(expected)}"
        )
    if games != {(store["itch_user"], store["slug"])}:
        problems.append(
            f"release.yml: itch.io game(s) {sorted(games)} differ from "
            f"{store['itch_user']}/{store['slug']}"
        )
    if store["url"] != f"https://{store['itch_user']}.itch.io/{store['slug']}":
        problems.append("url: does not match itch_user and slug")
    problems += [
        f"github_release_files: '{item['file']}' is not in release.yml"
        for item in store["github_release_files"]
        if item["file"] not in workflow_text
    ]
    return problems


def _check_uploads(store: dict[str, Any]) -> list[str]:
    problems = [
        f"uploads: '{u['file']}' ticks unknown platform '{box}'"
        for u in store["uploads"]
        for box in u["executable_for"]
        if box not in store["platforms"]
    ]
    embeds = [u for u in store["uploads"] if u.get("kind")]
    if store["kind"] == "HTML" and len(embeds) != 1:
        problems.append(
            "uploads: an HTML page needs exactly one upload with a 'kind' (the embed)"
        )
    return problems


def lookup(store: dict[str, Any], path: str, version: str) -> str:
    value: Any = {**store, "version": version}
    for part in path.split("."):
        if not isinstance(value, dict) or part not in value:
            raise StoreError(f"description: unknown placeholder '{{{{{path}}}}}'")
        value = value[part]
    return str(value)


def inline_html(text: str, store: dict[str, Any], version: str) -> str:
    """One string of description text as HTML: placeholders, **strong**, `code`, [link](url)."""
    text = PLACEHOLDER.sub(lambda m: lookup(store, m.group(1), version), text)
    out: list[str] = []
    position = 0
    for match in INLINE.finditer(text):
        out.append(html.escape(text[position : match.start()], quote=False))
        strong, code, label, href = match.groups()
        if strong is not None:
            out.append(f"<strong>{html.escape(strong, quote=False)}</strong>")
        elif code is not None:
            out.append(f"<code>{html.escape(code, quote=False)}</code>")
        else:
            out.append(
                f'<a href="{html.escape(href, quote=True)}">{html.escape(label, quote=False)}</a>'
            )
        position = match.end()
    out.append(html.escape(text[position:], quote=False))
    return "".join(out)


def render_description(store: dict[str, Any], version: str) -> str:
    sections: list[str] = []
    for section in store["description"]:
        lines = [f"<h2>{inline_html(section['heading'], store, version)}</h2>"]
        for block in section["blocks"]:
            if "p" in block:
                lines.append(f"<p>{inline_html(block['p'], store, version)}</p>")
            elif "ul" in block:
                lines.append("<ul>")
                lines += [
                    f"  <li>{inline_html(item, store, version)}</li>"
                    for item in block["ul"]
                ]
                lines.append("</ul>")
            elif "image" in block:
                image = block["image"]
                lines.append(
                    f'<p><img src="{html.escape(image["src"], quote=True)}" '
                    f'alt="{html.escape(image["alt"], quote=True)}"></p>'
                )
            else:
                raise StoreError(
                    f"description: unknown block {sorted(block)} (use p, ul, image)"
                )
        sections.append("\n".join(lines))
    return "\n\n".join(sections) + "\n"


def render_checklist(store: dict[str, Any], config: StoreConfig) -> str:
    version = project_version(config)
    folder = config.store_dir.as_posix()
    embed = store["browser_embed"]
    ai = store["ai_disclosure"]
    media = store["media"]
    rows = [
        (
            "Title / project URL",
            f"{store['title']} / `{store['slug']}` ({store['url']})",
        ),
        ("Short description or tagline", store["tagline"]),
        ("Classification", store["classification"]),
        ("Kind of project", store["kind"]),
        ("Release status", f"{store['release_status']} (as of {version})"),
        ("Platforms", ", ".join(store["platforms"])),
        ("Genre", ", ".join(store["genre"])),
        ("Tags (max 10)", ", ".join(store["tags"])),
        ("Languages", ", ".join(store["languages"].values())),
        ("Inputs", ", ".join(store["inputs"])),
        ("Pricing", store["pricing"]),
        ("Description", f"paste `{folder}/description.html` in HTML mode"),
        ("App store links", store["app_store_links"]),
        ("Custom noun", store["custom_noun"]),
        ("Gameplay video or trailer", store["trailer"]),
        ("Community", _community(store["community"])),
        ("Visibility and access", store["visibility"]),
        ("Cover image", f"`{media['cover']}`"),
        ("Banner", _banner(media)),
        ("Icon", f"`{media['icon']}`"),
        (
            "GitHub social preview",
            f"`{media['social_preview']}` (repository Settings, by hand)",
        ),
    ]
    lines = [
        "# Store page checklist",
        "",
        f"<!-- Generated by {config.generator} from {folder}/store.yaml; don't edit by hand. -->",
        "",
        f"What to set on the edit page of <{store['url']}>, field by field. Edit `store.yaml`,",
        f"run `uv run python {config.generator}`, then paste. The reasoning behind the values is in",
        "[README.md](README.md).",
        "",
        "| Field | Value |",
        "|---|---|",
        *[f"| {name} | {_cell(value)} |" for name, value in rows],
        "",
        "## Uploads",
        "",
        "The release workflow's butler jobs push the builds to these channels; itch.io names the",
        'files after them. Tick the "Executable for" boxes so the right download buttons and',
        "platform filters show.",
        "",
        "| File | Butler channel | Executable for | Kind |",
        "|---|---|---|---|",
    ]
    for upload in store["uploads"]:
        lines.append(
            f"| `{_cell(upload['file'])}` | `{_cell(upload['channel'])}` | "
            f"{_cell(', '.join(upload['executable_for']) or 'none')} | "
            f"{_cell(upload.get('kind', 'default'))} |"
        )
    if store["github_release_files"]:
        lines += [
            "",
            "Only on the [GitHub release]("
            f"{store['repo']}/releases/latest) (not uploaded to itch.io): "
            + "; ".join(
                f"`{f['file']}` ({f['note']})" for f in store["github_release_files"]
            )
            + ".",
        ]
    lines += [
        "",
        "## Browser embed",
        "",
        f"- Size: {embed['width']} x {embed['height']}",
        f"- Fullscreen button: {'on' if embed['fullscreen_button'] else 'off'}",
        f"- Mobile friendly: {'on' if embed['mobile_friendly'] else 'off'}",
        f"- Why: {embed['note']}",
        "",
        "## AI disclosure",
        "",
        f"- Uses AI: {'yes' if ai['uses_ai'] else 'no'}",
        f"- Kinds: {', '.join(ai['kinds'])}",
        f"- {' '.join(str(ai['kinds_note']).split())}",
        "- Statement of AI usage (shown publicly):",
        "",
        f"> {' '.join(str(ai['statement']).split())}",
        "",
        "## Download and install instructions",
        "",
        "Paste into the field:",
        "",
        "```",
        str(store["install_instructions"]).rstrip("\n"),
        "```",
        "",
        "## Screenshots",
        "",
        "Upload in this order (1920x1080):",
        "",
        *[f"{i}. `{path}`" for i, path in enumerate(media["screenshots"], 1)],
        "",
        "## Theme",
        "",
        'Set in the theme editor of the live page ("Edit theme").',
        "",
        "| Group | Setting | Value |",
        "|---|---|---|",
    ]
    theme = store["theme"]
    lines += [
        f"| Color | BG | `{theme['bg']}` |",
        f"| Color | BG 2 | `{theme['bg2']}` |",
        f"| Color | Text | `{theme['text']}` |",
        f"| Color | Link | `{theme['link']}` |",
        f"| Text | Font | {_cell(theme['font'])} |",
        f"| Text | Size | {_cell(theme['text_size'])} |",
        f"| Layout | Screenshots | {_cell(theme['screenshots_layout'])} |",
        f"| Images | Banner | {_theme_banner(media, theme)} |",
        f"| Images | Background | {_cell(theme['background_image'])} |",
        "",
        f"Author link: [{store['author']['name']}]({store['author']['url']}).",
        "",
    ]
    return "\n".join(lines)


def _banner(media: dict[str, Any]) -> str:
    if media["banner"] is None:
        return "none"
    return f"`{media['banner']}` (preview: `{media['banner_preview']}`)"


def _theme_banner(media: dict[str, Any], theme: dict[str, Any]) -> str:
    if media["banner"] is None:
        return "none"
    return f"`{media['banner']}`, align {_cell(theme['banner_align'])}"


def _cell(value: str) -> str:
    return " ".join(str(value).split()).replace("|", "\\|")


def _community(community: dict[str, Any]) -> str:
    comments = "on" if community["comments"] else "off"
    board = "on" if community["discussion_board"] else "off"
    return f"Comments {comments}, discussion board {board}. {community['note']}"


def outputs(store: dict[str, Any], config: StoreConfig) -> dict[Path, str]:
    return {
        config.description: render_description(store, project_version(config)),
        config.checklist: render_checklist(store, config),
    }


def _display(path: Path, config: StoreConfig) -> str:
    try:
        return path.relative_to(config.root).as_posix()
    except ValueError:
        return str(path)


def generate(config: StoreConfig, *, check: bool) -> int:
    """`gen` writes what is out of date; with `check` it only reports it."""
    store = load_store(config)
    problems = validate(store, config)
    if problems:
        print("store.yaml disagrees with the repo:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    stale = []
    for path, text in outputs(store, config).items():
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current == text:
            continue
        if check:
            stale.append(path.name)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
            print(f"wrote {_display(path, config)}")
    if stale:
        print(
            f"out of date: {', '.join(stale)}; run {config.generator}",
            file=sys.stderr,
        )
        return 1
    return 0


def main(
    argv: list[str] | None = None,
    *,
    config: StoreConfig | None = None,
    fetch: Callable[[str], str] | None = None,
) -> int:
    """The command line: `gen`, `check` and `drift`.

    A game's own script passes its `config`; without one, `--root` (default: the
    current folder) and `--lang-dir` build the default config. `fetch` replaces the
    page download of `drift` (tests).
    """
    parser = argparse.ArgumentParser(
        prog="python -m pygamine.devtools.store",
        description=(__doc__ or "").split("\n\n")[0],
    )
    parser.add_argument(
        "--root", type=Path, default=Path(), help="the game's repo root (default: .)"
    )
    parser.add_argument(
        "--lang-dir",
        type=Path,
        help="folder of <code>.yaml language files to compare with store.yaml "
        "(default: config/lang; skipped when it doesn't exist)",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("gen", help="rewrite description.html and CHECKLIST.md")
    commands.add_parser("check", help="exit 1 if a generated file is out of date")
    drift = commands.add_parser(
        "drift", help="compare the public itch.io page with store.yaml"
    )
    drift.add_argument(
        "--html", type=Path, help="read this saved page instead of fetching"
    )
    drift.add_argument("--report", type=Path, help="also write the report to this file")
    args = parser.parse_args(argv)
    if config is not None and (args.root != Path() or args.lang_dir is not None):
        parser.error(
            "--root and --lang-dir can't be used when the game's script passes its config"
        )
    if config is None:
        config = StoreConfig(root=args.root.resolve())
        if args.lang_dir is not None:
            config = replace(config, lang_dir=args.lang_dir)
    if args.command == "drift":
        from pygamine.devtools import store_drift

        return store_drift.main(
            config, html=args.html, report_path=args.report, fetch=fetch
        )
    return generate(config, check=args.command == "check")


if __name__ == "__main__":
    sys.exit(main())
