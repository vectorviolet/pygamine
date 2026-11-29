"""Compare the public itch.io page with docs/store/store.yaml and report what differs.

    python -m pygamine.devtools.store drift                    # fetch the live page
    python -m pygamine.devtools.store drift --html page.html   # use a saved copy
    python -m pygamine.devtools.store drift --report out.md    # also write the report

No login and no secrets: a plain GET of the public page. Exit code 0: the page matches,
1: it differs (the report lists each field), 2: the page could not be fetched or parsed.
The reusable workflow pygamine/.github/workflows/store-drift.yml (called weekly by each
game) opens or updates one issue from the report, and closes it when everything matches.

Compared, per field: title, tagline, status, platforms, genre, tags, AI disclosure (kinds
and statement), the description's text and its links. The checks that the page can't show
(upload files, theme, embed size) stay in the checklist for the owner.
"""

from __future__ import annotations

import http.client
import sys
import urllib.request
from collections.abc import Callable
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from pygamine.devtools import store
from pygamine.devtools.store import StoreConfig

USER_AGENT = "Mozilla/5.0 (compatible; store-drift-check)"
# Edit-page labels that the public page shows under another name.
PLATFORM_LABELS = {"Web": "HTML5"}
AI_KIND_LABELS = {"Text & Dialog": "Text", "Sounds": "Audio"}
VOID = {"br", "img", "hr", "meta", "link", "input"}


class PageError(ValueError):
    """The page lacks something the check reads (the layout may have changed)."""


class PageParser(HTMLParser):
    """Collects the visible facts of an itch.io game page."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.title = ""
        self.rows: dict[str, list[str]] = {}
        self.statement = ""
        self.description_text: list[str] = []
        self.description_links: list[str] = []
        self._row: str | None = None
        self._cell = 0
        self._in_title = False
        self._stack: list[tuple[str, str]] = []  # (tag, role)

    def _depth_of(self, role: str) -> int:
        return sum(1 for _, r in self._stack if r == role)

    def _role(self, tag: str, classes: list[str]) -> str:
        """What a tag is for the parse; a row or cell also moves the table position."""
        if tag == "div" and "formatted_description" in classes:
            return "description"
        if tag == "div" and "ai_disclosure_statement" in classes:
            return "statement"
        if tag == "tr":
            self._row = None
            self._cell = 0
            return "row"
        if tag == "td":
            self._cell += 1
            return "cell"
        return ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: v or "" for k, v in attrs}
        if tag == "meta" and a.get("name") == "description":
            self.meta["description"] = a.get("content", "")
        if tag == "h1" and a.get("itemprop") == "name":
            self._in_title = True
        role = self._role(tag, a.get("class", "").split())
        if tag == "a" and self._depth_of("description"):
            self.description_links.append(a.get("href", ""))
        if tag not in VOID:
            self._stack.append((tag, role))
        if tag == "a" and self._depth_of("cell") and self._cell == 2 and self._row:
            self.rows.setdefault(self._row, []).append("")

    def handle_endtag(self, tag: str) -> None:
        if tag == "h1":
            self._in_title = False
        if tag in VOID:
            return
        if not any(open_tag == tag for open_tag, _ in self._stack):
            return  # a stray end tag must not empty the stack
        while self._stack:
            popped, _ = self._stack.pop()
            if popped == tag:
                break

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        if self._depth_of("description"):
            self.description_text.append(data)
        if self._depth_of("statement"):
            self.statement += data
            return
        if self._depth_of("cell"):
            text = data.strip()
            if not text:
                return
            if self._cell == 1:
                self._row = text
            elif self._cell == 2 and self._row and self._stack[-1][0] == "a":
                self.rows[self._row][-1] += text


def normalize(text: str) -> str:
    return " ".join(text.split())


def parse_page(page: str, uses_ai: bool = True) -> dict[str, Any]:
    parser = PageParser()
    parser.feed(page)
    if (
        not parser.title
        or "description" not in parser.meta
        or not parser.description_text
    ):
        raise PageError(
            "title, meta description or description not found; did itch.io's layout change?"
        )
    rows = parser.rows
    required = ["Status", "Platforms", "Genre", "Tags"]
    if uses_ai:
        required.append("AI Disclosure")
    missing = [name for name in required if not rows.get(name)]
    if uses_ai and not parser.statement.strip():
        missing.append("the AI disclosure statement")
    if missing:
        raise PageError(
            f"info table row(s) not found: {', '.join(missing)}; "
            "did itch.io's layout change?"
        )
    return {
        "title": normalize(parser.title),
        "tagline": normalize(parser.meta["description"]),
        "status": rows["Status"],
        "platforms": rows["Platforms"],
        "genre": rows["Genre"],
        "tags": rows["Tags"],
        "ai_kinds": rows.get("AI Disclosure", []),
        "ai_statement": normalize(parser.statement),
        "description": normalize("".join(parser.description_text)),
        "links": sorted({link for link in parser.description_links if link}),
    }


def expected(data: dict[str, Any], version: str) -> dict[str, Any]:
    """The same fields, from store.yaml and its generated description."""
    description = PageParser()
    description.feed(
        f'<div class="formatted_description">{store.render_description(data, version)}</div>'
    )
    ai = data["ai_disclosure"]
    return {
        "title": data["title"],
        "tagline": normalize(data["tagline"]),
        "status": [data["release_status"]],
        "platforms": [PLATFORM_LABELS.get(p, p) for p in data["platforms"]],
        "genre": list(data["genre"]),
        "tags": [str(t) for t in data["tags"]],
        "ai_kinds": [AI_KIND_LABELS.get(k, k) for k in ai["kinds"]]
        if ai["uses_ai"]
        else [],
        "ai_statement": normalize(str(ai["statement"])) if ai["uses_ai"] else "",
        "description": normalize("".join(description.description_text)),
        "links": sorted({link for link in description.description_links if link}),
    }


def compare(
    want: dict[str, Any], got: dict[str, Any], description_file: str
) -> list[str]:
    """One line per differing field; `description_file` names the generated
    description a person pastes."""
    lines = []
    for field, expect in want.items():
        actual = got[field]
        if isinstance(expect, list) and field != "links":
            same = sorted(x.lower() for x in expect) == sorted(
                x.lower() for x in actual
            )
        else:
            same = expect == actual
        # The AI disclosure row also holds the "AI Assisted" label next to the kinds.
        if field == "ai_kinds" and not same:
            same = sorted(x.lower() for x in expect) == sorted(
                x.lower() for x in actual if x.lower() != "ai assisted"
            )
        if same:
            continue
        if field == "description":
            lines.append(
                f"- **description**: {describe_text_diff(expect, actual, description_file)}"
            )
        elif field == "links":
            missing = [x for x in expect if x not in actual]
            extra = [x for x in actual if x not in expect]
            lines.append(
                f"- **description links**: missing on the page {missing}, only on the page {extra}"
            )
        else:
            lines.append(
                f"- **{field}**: store.yaml has `{expect}`, the page shows `{actual}`"
            )
    return lines


def describe_text_diff(expect: str, actual: str, description_file: str) -> str:
    """Where the two texts first differ, with a little context."""
    index = next(
        (i for i, (a, b) in enumerate(zip(expect, actual)) if a != b),
        min(len(expect), len(actual)),
    )
    start = max(0, index - 30)
    return (
        f"first difference at character {index}: store.yaml has `...{expect[start : index + 60]}...`, "
        f"the page shows `...{actual[start : index + 60]}...` (paste {description_file})"
    )


def fetch_page(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310 (fixed https URL)
        return response.read().decode("utf-8")


def report(data: dict[str, Any], differences: list[str], config: StoreConfig) -> str:
    folder = config.store_dir.as_posix()
    if not differences:
        return f"The itch.io page <{data['url']}> matches {folder}.\n"
    return (
        f"The public itch.io page <{data['url']}> differs from `{folder}/store.yaml` "
        f"in these fields. Paste the generated `{folder}/description.html` and set the fields "
        f"from `{folder}/CHECKLIST.md`, or fix the YAML if the page is right.\n\n"
        + "\n".join(differences)
        + "\n"
    )


def main(
    config: StoreConfig,
    *,
    html: Path | None = None,
    report_path: Path | None = None,
    fetch: Callable[[str], str] | None = None,
) -> int:
    """Exit code 0: the page matches, 1: it differs, 2: it could not be checked.

    `html` reads a saved page instead of fetching; `fetch` replaces the download.
    """
    try:
        return run(
            config, html=html, report_path=report_path, fetch=fetch or fetch_page
        )
    except Exception as error:  # noqa: BLE001 (any failure is "could not check", never "differs")
        print(f"could not check the page: {error!r}", file=sys.stderr)
        return 2


def run(
    config: StoreConfig,
    *,
    html: Path | None,
    report_path: Path | None,
    fetch: Callable[[str], str],
) -> int:
    data = store.load_store(config)
    problems = store.validate(data, config)
    if problems:
        print(
            f"store.yaml is invalid; run {config.generator}\n" + "\n".join(problems),
            file=sys.stderr,
        )
        return 2
    try:
        page = html.read_text(encoding="utf-8") if html else fetch(data["url"])
        got = parse_page(page, data["ai_disclosure"]["uses_ai"])
    except (OSError, ValueError, http.client.HTTPException, PageError) as error:
        print(f"could not read the page: {error}", file=sys.stderr)
        return 2
    folder = config.store_dir.as_posix()
    differences = compare(
        expected(data, store.project_version(config)),
        got,
        f"{folder}/description.html",
    )
    text = report(data, differences, config)
    print(text)
    if report_path:
        report_path.write_text(text, encoding="utf-8", newline="\n")
    return 1 if differences else 0
