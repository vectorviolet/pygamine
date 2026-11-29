# 0008. A shared web build: one module, one loader template

Status: accepted (owner, 2026-11-29: shared tooling lives in pygamine). Issue: #77.

## Context

Chokepoint, Highrise, The Hunted and Logic Games each kept a `scripts/build_web.py` and a
`web/template.tmpl` (pygbag's loading page). They differed in names and in a few settings, and
drifted: Logic Games' build missed PyYAML vendoring and its browser build could not start
(logic-games#26), the other builds shipped PyYAML without its license, and all four loaders drew
Chrome's focus ring around the canvas (logic-games#27). Each fix had to be made four times.

## Decision

- **One module**, `pygamine.devtools.web_build`, next to the other devtools (a plain submodule,
  imported by path like `pygamine.devtools.smoke`). A game's script builds a `WebBuildConfig`
  and calls `main(CONFIG, ROOT)`.
- **The config holds only what differs:** bundle name, display name, logo (a PNG, `LogoImage`,
  or title text, `TitleText`), icon, screen size, loader colors (`LoaderLook`), folders and files
  to copy, assets to leave out, extra pure-Python packages, and whether pygamine's licenses are
  merged into a top-level `licenses/`. Everything else is pygamine's: the staging rules, the
  excluded splash clip, PyYAML (always) with its license text, the one pygbag pin
  (`PYGBAG_VERSION`), and the itch.io HTML5 limits check.
- **One loader template** ships as package data (`devtools/web_template.tmpl`) with `@@NAME@@`
  placeholders, filled at build time and written to `build/web-template/template.tmpl` for
  pygbag. Its CDN URLs come from the pin, so they can't drift from it. `outline: none` is on the
  canvas. Placeholders (not `str.format`) because the page is full of braces.
- **Steps are separate functions** (`check_inputs`, `stage`, `render_template`, `run_pygbag`,
  `check_itch_limits`, `build`), and `build` takes the pygbag runner, so tests and
  `--stage-only` never need internet. Inputs are all checked before an old stage is removed.
- **The limits check moves from each release workflow's shell into Python**; it runs at the end
  of `build`, and `--check-limits` checks an existing `build/web` so a workflow can keep a
  separate step.
- **`web/main.py` stays in each game**: it is the game's code (and its PEP 723 dependencies,
  such as pytmx, which pygbag installs in the browser).

## Consequences

- Adoption is one PR per game: replace the script, delete `web/template.tmpl`, trim the tests.
  Small differences against today's builds are listed in the PR that introduced this.
- The `<h1>` title of a text logo replaces The Hunted's `<div>`; the page title uses the display
  name (Highrise and Chokepoint had it lowercase).
- A game that doesn't use PyYAML still vendors it: the engine needs it.

## Rejected

- A template per game with shared helpers only: the look is the only real difference and fits in
  the config.
- Reading the template's CSS from a theme file: more indirection than six colors need.
