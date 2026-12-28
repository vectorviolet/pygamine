# Game project standard

What every active VectorViolet game built on pygamine has, on the model of chokepoint and
highrise. A new or revived project is "up to standard" when every box below is ticked. When a
copy-from file is named, copy it from highrise (the cleaner of the two) and adjust names.

## Engine

- [ ] `src/pygamine/` is the pygamine submodule, on the same version as the other active games.
- [ ] `pygamine` is an editable path dependency in `pyproject.toml` (`[tool.uv.sources]`).

## Tooling (`pyproject.toml`, `uv.lock`)

- [ ] uv with a committed `uv.lock`. Dependency groups: `dev` (pytest, pytest-cov, ruff, mypy,
      codespell, type stubs) and `build` (pyinstaller).
- [ ] ruff and mypy pinned to exact versions, the same in every repo.
- [ ] `[tool.ruff]`: line length 88, black-style format, the narrow rule set (F, return-type
      ANN rules, PLR6301, complexity caps), `src/pygamine` excluded.
- [ ] `[tool.codespell]`: American English (`en-GB_to_en-US` plus pygamine's shared word list):
      `dictionary = "./src/pygamine/pygamine/devtools/codespell-en-us.txt,-"` (add a game's own
      list before the `-` if it needs one). No game keeps its own copy of the list. The
      `spelling` CI job checks out the submodule (`submodules: recursive`) so codespell can
      read it.
- [ ] `[tool.mypy]` checks `src/`. Optional types are fixed at the source; use asserts, not
      silent guards.

## CI (`.github/workflows/ci.yml`)

- [ ] Jobs: `lint` (ruff check + format check), `spelling`, `typecheck`, `engine-tests`,
      `app-tests` (with coverage badge), smoke test (`scripts/smoke_test.py`), web stage check.
- [ ] Every job is a required check in the `main` ruleset.
- [ ] Triggers: pushes to `main`, pull requests to `main`, and `merge_group` (the merge queue
      needs its own runs). Concurrency keyed on the event; runs on `main` are never canceled.
- [ ] The coverage badge is published to the orphan `badges` branch, never committed to `main`
      (the ruleset rejects it).
- [ ] `.github/dependabot.yml`: weekly uv updates in one grouped PR.
- [ ] `.coderabbit.yaml` (copied from highrise; adjust the tests rule) and CodeQL default
      setup on.

## Release (`.github/workflows/release.yml`)

- [ ] Triggered by a `v*` tag pushed after a "Release x.y.z" PR (version bump + CHANGELOG).
- [ ] Builds, all attached to the GitHub release:
  - [ ] desktop zips for Windows, macOS and Linux (PyInstaller, `<game>.spec`);
  - [ ] the browser build (`web/`, `scripts/build_web.py`, pygbag) as `<game>-web.zip`;
  - [ ] the Windows installer (`packaging/<game>.iss`, Inno Setup) as
        `<game>-windows-setup.exe`.
- [ ] Release and deployment are separate: the tag builds once and creates the GitHub release
      (its files never change); deploy jobs push those same files to the stores.

## Deployment (`.github/workflows/deploy-itch.yml`)

- [ ] A reusable workflow (`workflow_call`) that downloads a release's files and pushes them to
      itch.io with butler (desktop channels + `html5`). `release.yml` calls it at the end: a
      release made with `GITHUB_TOKEN` does not trigger a `release: published` workflow.
- [ ] It also has `workflow_dispatch` with a tag input, to redeploy an existing release without
      rebuilding.
- [ ] The deploy job runs in the `itch-io` environment (URL = the itch.io page), with the owner
      as required reviewer, so every deploy waits for approval and shows under Deployments.
      `BUTLER_API_KEY` is an environment secret, not a repo or org secret.

## Web build

- [ ] `web/main.py` is the game's browser entry point (it runs `run_async()`); it stays in the
      game.
- [ ] `scripts/build_web.py` is a `WebBuildConfig` and `main(CONFIG, ROOT)` from
      `pygamine.devtools.web_build`, nothing more. No game keeps its own `web/template.tmpl`,
      pygbag pin, PyYAML vendoring or itch.io limits check: they live in pygamine, so a fix
      lands once. Look (logo or title text, colors) goes in the config.
- [ ] CI runs `scripts/build_web.py --stage-only`; the release build runs it without flags
      (pygbag, then the itch.io HTML5 limits check; `--check-limits` re-checks `build/web`).
- [ ] The game's `tests/test_build_web.py` checks its config (the files it names exist, its
      loader color pairs have at least 7:1 contrast), not the build itself.
- [ ] A browser smoke test starts the built bundle in headless Chrome: the reusable workflow
      `.github/workflows/web-smoke.yml` (pinned by ref, like `store-drift.yml`) calls
      `python -m pygamine.devtools.web_smoke` after `scripts/build_web.py`. It needs the
      network (pygbag's CDN) and Chrome, so it runs on pushes to `main` and on release, not as
      a required check (ADR 0012). The game's `web/main.py` runs `Application.run_async()`,
      which reports the first frame (`pygamine.web.announce_running()`).

## Store page (itch.io)

- [ ] `docs/store/store.yaml` is the one source of truth for the itch.io page: every edit-page
      field, the description text, the media paths and the theme. Nobody edits the generated
      files by hand.
- [ ] `docs/store/description.html` and `docs/store/CHECKLIST.md` are generated from it by
      `python -m pygamine.devtools.store gen`; `check` runs in CI (through the store tests)
      and fails when they are stale or store.yaml disagrees with the repo (version, release
      workflow channels, languages, files). A game with non-default settings keeps a small
      `scripts/gen_store.py` with a `StoreConfig` and `main(config=CONFIG)`; no game keeps its
      own copy of the generator.
- [ ] `tests/test_store.py` and `tests/test_store_drift.py` are a `StoreConfig` and a subclass
      of `StoreChecks` / `StoreDriftChecks` (`pygamine.devtools.store_testing`), plus a saved
      copy of the live page (`tests/fixtures/itch_<game>.html`) and the game's own assertions.
- [ ] `.github/workflows/store-drift.yml` is a weekly `schedule` (and `workflow_dispatch`)
      caller of pygamine's reusable workflow, pinned by ref (`uses: ...@<ref>`, with
      `pygamine-ref` set to the same ref) and with `issues: write`. It is read-only for the
      page: it opens or updates one issue listing the fields that differ, and closes it when
      they match.
- [ ] No automated page edit, and why: itch.io has no API for editing a game page, and a
      browser login would need secrets in CI. The owner pastes `description.html` and sets
      the fields from `CHECKLIST.md` by hand.
- [ ] The author link on the page is the owner's LinkedIn profile.

## Repository

- [ ] `main` ruleset: PR only, required checks green, branch up to date, no force push or
      deletion; `v*` tags can't be moved or deleted. (Rulesets need a public repo or GitHub Pro.)
- [ ] The repo is on the Roadmap board, and every issue has a milestone (next release, 1.1,
      Someday).
- [ ] About box: a one-line description ending in "Python + pygame-ce.", the itch.io page as
      the website, and topics (`2d-game`, `game`, `indie-game`, `pygame`, `pygame-ce`,
      `python`, plus the genre).
- [ ] Social preview: `docs/design/social-preview.png` (1280x640, the logo over game art),
      uploaded by hand in Settings > Social preview (GitHub has no API for it).
- [ ] Private vulnerability reporting and Dependabot alerts are on (Settings > Security), to go
      with `SECURITY.md`.
- [ ] Settings > General: automatically delete head branches on.

## Files

- [ ] `README.md` (badge row: CI, release, license, coverage, Python | pygame-ce; preview GIF
      and screenshots at 1920x1080), `CHANGELOG.md`, `LICENSE` (MIT),
      `CONTRIBUTING.md`, `SECURITY.md`, `CREDITS.md`, `CLAUDE.md`.
- [ ] `licenses/`: license texts of the bundled software (pygame-ce and its libraries).
- [ ] `docs/ARCHITECTURE.md`, `docs/devlog/` (an illustrated entry per feature or design
      decision), `docs/decisions/` (ADRs), `docs/store/` (itch.io page material, see Store page).
- [ ] The index tables in `docs/devlog/README.md` and `docs/decisions/README.md` are generated
      from the entry files (each carries an `<!-- index | refs: ... -->` comment) by
      `python -m pygamine.devtools.devlog_index gen` (run from the repo root, nothing else to
      pass; the README markers name that command once the game's script is gone; the PR that deletes
      `scripts/gen_devlog_index.py` runs `gen` once and commits both READMEs, because the
      marker changes); `check` runs in CI through
      `tests/test_devlog_index.py`, which is a `DevlogIndexConfig` and a subclass of
      `DevlogIndexChecks` (`pygamine.devtools.devlog_index_testing`). No game keeps its own
      `scripts/gen_devlog_index.py`; a game with non-default settings keeps a small one with
      a config and `main(config=CONFIG)`.

## Assets and licensing

- [ ] Every file under `assets/` is listed in `assets/SOURCES.yaml` with its pack, author, URL
      and license. No `unknown` sources and no open `todo`s.
- [ ] Only CC0, CC BY or OFL. Anything else needs the owner's OK first.
- [ ] The game's own art (AI-generated or not) ships under the game's MIT license, like the code;
      credit AI art with `generated_with` in SOURCES.yaml.
- [ ] Each pack is kept, as downloaded, in the asset library, under the same slug as in
      SOURCES.yaml. The asset library holds third-party downloads only: never a copy of a
      game's files, and never the game's own art.
- [ ] The asset table in `CREDITS.md` is generated from SOURCES.yaml
      (`scripts/gen_credits.py`), and the game has an in-game CREDITS page with the same list.

### Where art files live

Every file has one home, so no copy goes stale:

| Folder | Holds | Shipped |
|---|---|---|
| `assets/` | What the game loads, at game size. | yes |
| `art/` | The game's own source art: high-resolution masters, candidates the owner picked from, generation prompts, layered or editable files, and anything needed to re-export `assets/`. | no |
| `docs/` (`docs/design/`, `docs/screenshots/`, `docs/store/`, `docs/devlog/`) | What the README, the store page and the devlog show: cover, banner, icon master, social preview, screenshots. | no |
| `scripts/` | The tools that make or process art (`make_icon.py`, generators). They are code, checked by ruff and mypy like the rest. | no |

- [ ] `art/` is at the repo root and has a `README.md` saying what each subfolder is and how it
      becomes `assets/` (which script, which settings). Builds never copy it: the PyInstaller
      spec's `datas` and `WebBuildConfig.copied_dirs` name the folders they ship.
- [ ] Keep `art/` to what is worth re-exporting from: final masters and the picked candidates,
      not every raw generation or log. Very large or numerous working files stay out of the
      repo and are deleted once the art is final.
- [ ] Third-party files never go in `art/` (they stay in the asset library); `art/` files are
      the game's own, MIT like the code.

## User interface

Rules for every menu, popup and HUD, in small games too. An existing screen that breaks one is
fixed when it is next restyled; a new screen follows them from the start.

- [ ] One panel style across the game: menus, popups, settings and HUD panels share their
      background, corners, fonts and title style.
- [ ] One "selected" look for mouse hover and keyboard or gamepad focus, the same on every
      control, and at least as readable as the control's normal look. Exactly one control has it
      at a time.
- [ ] Gray means unavailable and nothing else, so it is never the hover or focus look.
- [ ] Text contrast is at least 4.5:1 against what is behind it, or 3:1 for large text (24 px and
      up, or 19 px and up in bold, at the size drawn), in every state of a control. A disabled
      control is exempt. A test measures the button and panel color pairs.
- [ ] A button stands out from the panel it is on.
- [ ] One main action per screen or popup, in the accent color (Play, Resume, Play again); the
      other actions are quieter.
- [ ] Actions of the same importance share one size and one text size. A caption that doesn't fit
      is reworded, or the whole group gets smaller, never one button alone.
- [ ] Back is not one of the options: it is a small button at the lower left, in the same place
      and size on every page, and Esc does the same. In a pause menu the button that returns to
      the game is the main action and is called Resume.
- [ ] Red buttons are only for destructive actions. An action that can't be undone (deleting a
      save, resetting the settings) asks first, with Cancel focused.
- [ ] Text says what the player gets, in plain words ("Music volume", not "BGM volume"), and the
      same thing has the same name everywhere.
- [ ] No screen says the same thing twice, and a card or row shows only what the player needs to
      choose.

## Game

- [ ] If the game saves anything, saves go in the user data folder in packaged builds (pygamine
      `packaged_data_dir`) and in localStorage in the browser build. Tests and play-tests never
      touch real saves.
- [ ] The game calls `pygamine.app.logs.setup(...)` at startup and has a Logs button in Settings
      (`logs.open_logs_folder()`, shown when `logs.can_open_logs_folder()`). `logs/` is in
      `.gitignore`, and `notice.last_session_crashed` and `notice.last_session_crashed_no_button`
      are translated.
- [ ] The game's entry point runs through `logs.run_guarded` so a packaged build shows one crash
      dialog.

### Optional (larger games)

Not required: a small game (like The Hunted) is up to standard without them. A game that grows
a settings page or several menus should add them.

- [ ] Settings: master volume, language and UI scale, saved when changed.
- [ ] UI built from YAML panels and config through pygamine's `PanelManager`.
