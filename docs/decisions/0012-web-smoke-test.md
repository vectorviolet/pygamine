# 0012. A browser smoke test for the web build

Status: proposed. Issue: #91.

## Context

CI only stages each game's web bundle; nothing starts it. Logic Games 0.2.0 shipped a browser
build that stopped at "could not start" (`No module named 'yaml'`, logic-games#26), which a
real start would have caught.

## Decision

- **A devtool**, `python -m pygamine.devtools.web_smoke`, next to `web_build`. It takes a
  built bundle (`--bundle`, default `build/web`; the game's `scripts/build_web.py` builds it),
  serves it on 127.0.0.1, opens it in headless Chrome, clicks "CLICK TO PLAY" and waits.
- **Browser driver: Chrome's DevTools protocol over a small WebSocket client in the module
  (standard library only).** Chrome or Chromium must be installed; ubuntu runners have Chrome,
  and the tool finds the usual Windows and macOS install paths (`--chrome` or `CHROME_BIN`
  override). Adds no runtime or dev dependency to pygamine and nothing to download. The
  client is about 80 lines: the handshake, masked text frames, ping/close and fragments.
- **"Game is up" signal:** `pygamine.web.announce_running()` sets `window.pygamineRunning =
  true` and prints `pygamine: running`; `Application` calls it once, after its first frame
  (web only). The tool polls the flag, then keeps watching for `--settle` seconds (2) so a
  crash right after the first frame still fails.
- **Failure signals:** the loader's text ("could not start", "DOWNLOAD FAILED", "archive could
  not load") in the page, a Python traceback line in the console, or a timeout (`--timeout`,
  120 s). Exit code 0 passes, 1 fails, 2 is a setup problem (no bundle, no Chrome).
- **Evidence:** `console.log` and `screenshot.png` are written to `--out` on every run; the
  reusable workflow uploads them as an artifact when the job fails.
- **A reusable workflow**, `.github/workflows/web-smoke.yml` (`workflow_call` only, input
  `pygamine-ref` like `store-drift.yml`): checks out the game and the tool, builds the bundle
  with the game's own script and runs the tool with `--no-sandbox`.

## Consequences

- Needs the network: pygbag's runtime comes from `pygame-web.github.io/cdn/<pygbag
  version>/` on every start (the browser has no offline cache in a fresh profile), and the
  build runs pygbag through `uvx`. A CDN outage shows as a timeout; the failure message says
  pygbag needs the network.
- Measured on Windows with Chrome 158 against Logic Games: the browser run takes about 15 s
  (10 s on a failing bundle), the build about 5 s with pygbag cached; expect a minute or two
  cold on a runner.
- **Not a required check.** Network flakiness would block unrelated PRs, and making a check
  required needs the owner. Recommended: games run it on pushes to `main`, on release
  workflows and by hand, or as a non-required job on PRs.
- A game must be on a pygamine that has `announce_running()`; with an older one the game
  never reports in and the test times out.
- Wiring one game into CI is a separate PR in that game, after a release pins this.

## Rejected

- **Playwright (or Selenium):** a heavy dependency plus its own browser download (hundreds of
  MB) for what is one page load. Pyppeteer is unmaintained.
- **A `websockets` / `websocket-client` extra:** a dependency for 80 lines.
- **`--remote-debugging-pipe`:** needs extra file descriptors, awkward on Windows.
- **`chrome --dump-dom` with a virtual time budget:** no click, no console, no flag polling.
- **Reading the console only:** the game's own error panel is page text, not always a
  console line, and a silent hang prints nothing; the flag is the one positive signal.
