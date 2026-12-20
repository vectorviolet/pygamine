# 0009. Shared itch.io store tools and the drift workflow

Status: accepted (owner, 2026-11-29: shared tooling lives in pygamine). Issues: #78, #60.

## Context

Each game keeps the facts of its itch.io page in `docs/store/store.yaml` and renders the
page text from it. Chokepoint, Highrise, The Hunted and Logic Games each carried a
byte-identical `scripts/gen_store.py` (renders `description.html` and `CHECKLIST.md`,
cross-checks the repo) and `scripts/check_store_drift.py` (compares the live page with the
YAML), near-identical copies of their tests, and, in three of them, the weekly
`store-drift.yml` workflow. A fix had to be made four times.

## Decision

- **Two modules**, `pygamine.devtools.store` (generate, check, the `StoreConfig`, the
  command line) and `pygamine.devtools.store_drift` (parse the public page, compare, report).
  `python -m pygamine.devtools.store gen|check|drift` replaces the two scripts. A game that
  needs non-default settings keeps a few-line `scripts/gen_store.py` with a `StoreConfig`
  and `main(config=CONFIG)`, like `scripts/build_web.py` (ADR 0008).
- **The config holds only what differed or could:** the store folder, where the generated
  files go, the release workflow and pyproject paths, the language source (a folder of
  `<code>.yaml` files, or an explicit list, e.g. Logic Games' `i18n.LANGUAGES`, which
  replaces the folder), and the name of the generator script. The defaults are what the games
  do today, so adopting changes no output byte.
- **The generator's name is config** because CHECKLIST.md prints it (the header comment and
  the "run `uv run python ...`" line). Keeping the default `scripts/gen_store.py` keeps each
  game's committed CHECKLIST.md byte-identical; a game that drops its script sets the name
  it wants and regenerates once.
- **The page download is injectable** (`fetch=`), so the tests never touch the network.
- **Shared tests** are base classes in `pygamine.devtools.store_testing` (`StoreChecks`,
  `StoreDriftChecks`) that a game's test file subclasses with its config. What stays in the
  game: a saved copy of its live page and the assertions on what it says. pygamine runs the
  same classes on a sample game, so a change to the tools is checked before a game bumps.
  The module imports pytest, so only tests import it.
- **Called workflows count.** The butler channels come from the release workflow and every
  same-repo workflow it calls with `uses: ./.github/workflows/x.yml` (Standoff's `android.yml`),
  so `StoreConfig` still names one file. `android` is a known channel (platform Android).
- **The weekly check is a reusable workflow**, `.github/workflows/store-drift.yml`, with only
  `on: workflow_call`, so it never runs on pygamine's own pushes. A game keeps a few lines:
  the `schedule` trigger (a called workflow can't have its own), the permissions
  (`issues: write`) and `uses: vectorviolet/pygamine/.github/workflows/store-drift.yml@<ref>`.
  The required input `pygamine-ref` is the pygamine tag or commit whose tools run; it must be
  the same ref as after the `@`, so the workflow and the tools are one version (a called
  workflow can't read its own ref). The job checks out pygamine at that ref next to the game
  and runs the module with `PYTHONPATH`, so the game needs no submodule checkout in CI.
- **Read-only for the page, on purpose.** itch.io has no API to edit a game page and a
  browser login would need a secret in CI, so no workflow edits the page. The workflow opens
  or updates one issue listing the differing fields and closes it when they match; the owner
  pastes `description.html` and sets the fields from `CHECKLIST.md` by hand.
- The author link in store.yaml is the owner's LinkedIn profile (owner, 2026-11-28).

## Consequences

- Adoption is one PR per game: delete the two scripts, trim the two test files to a config,
  replace the workflow with the caller, pin the ref. The generated files stay byte-identical
  (checked on all four games before this change).
- The tools read the game's repo from the working directory (`--root` to change it).
- A change to itch.io's layout is fixed once, in `store_drift`, then bumped into each game.

## Rejected

- A workflow that edits the page: no API, and a login secret in CI.
- Reading the called workflow's ref automatically: not available to a reusable workflow, so
  the ref is an input.
- Test helpers as plain functions: base classes give each game one short class per file and
  keep the parametrized cases in one place.
