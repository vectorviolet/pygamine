"""Browser smoke test for the web build: starts `build/web` in headless Chrome.

    uv run python -m pygamine.devtools.web_smoke                  # test build/web
    uv run python -m pygamine.devtools.web_smoke --bundle DIR --timeout 180

CI only stages a game's web bundle; nothing ran it, so a bundle that stops at "could not
start" (logic-games#26: `No module named 'yaml'`) went unnoticed. This tool serves the
bundle on 127.0.0.1, opens it in headless Chrome, clicks pygbag's "CLICK TO PLAY" and waits
until the game reports it is running (`pygamine.web.announce_running()`, called by
`Application` after the first frame: the page flag `window.pygamineRunning`). It fails on
the loader's error text ("could not start", "DOWNLOAD FAILED", "archive could not load"),
on a Python traceback in the console, and on a timeout. Exit code 0 passes, 1 fails, 2 is a
usage or setup error (no bundle, no Chrome).

The console log (`console.log`) and a screenshot (`screenshot.png`) are written to `--out`
(default `build/web-smoke`) on every run, so CI uploads them when the test fails.

No dependency beyond the standard library and an installed Chrome or Chromium: it speaks
Chrome's DevTools protocol over a minimal WebSocket client (ADR 0012). The browser needs the
network: pygbag's runtime comes from its CDN (`pygame-web.github.io`) on every start.
"""

from __future__ import annotations

import argparse
import base64
import functools
import http.client
import http.server
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from pygamine.web import RUNNING_FLAG

DEFAULT_TIMEOUT = 120.0
# Seconds the game keeps running after the flag, to catch a crash right after the first
# frame.
DEFAULT_SETTLE = 2.0

# What the loader (pygamine's template, pygbag's own text) says when the game can't start.
FAILURE_TEXTS = ("could not start", "DOWNLOAD FAILED", "archive could not load")
# What a Python error prints to the console.
TRACEBACK_TEXT = "Traceback (most recent call last)"
# The prompt the loader shows once everything is downloaded and a click is needed.
CLICK_PROMPT = "CLICK TO PLAY"

CHROME_NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")
CHROME_PATHS = (
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
    "C:/Program Files (x86)/Google/Chrome/Application/chrome.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
)

# Read from the page on every poll.
STATE_JS = f"""JSON.stringify({{
  running: window.{RUNNING_FLAG} === true,
  infobox: (document.getElementById("infobox") || {{}}).innerText || "",
  body: document.body ? document.body.innerText.slice(0, 4000) : ""
}})"""


class SmokeError(Exception):
    """Something the test needs is missing or broken (not a failing game)."""


# --- A minimal WebSocket client (RFC 6455), just enough for Chrome's DevTools -----------


def encode_frame(opcode: int, payload: bytes, mask: bytes) -> bytes:
    """One masked, unfragmented client frame."""
    assert len(mask) == 4
    length = len(payload)
    if length < 126:
        head = struct.pack("!BB", 0x80 | opcode, 0x80 | length)
    elif length < 1 << 16:
        head = struct.pack("!BBH", 0x80 | opcode, 0x80 | 126, length)
    else:
        head = struct.pack("!BBQ", 0x80 | opcode, 0x80 | 127, length)
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    return head + mask + masked


def read_frame(read_exact: Callable[[int], bytes]) -> tuple[bool, int, bytes]:
    """Reads one frame (as a server sends it) through `read_exact(n)`. Returns
    (final fragment?, opcode, payload)."""
    first, second = read_exact(2)
    length = second & 0x7F
    if length == 126:
        (length,) = struct.unpack("!H", read_exact(2))
    elif length == 127:
        (length,) = struct.unpack("!Q", read_exact(8))
    mask = read_exact(4) if second & 0x80 else b""
    payload = read_exact(length)
    if mask:
        payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    return bool(first & 0x80), first & 0x0F, payload


OP_CONTINUATION, OP_TEXT, OP_CLOSE, OP_PING, OP_PONG = 0, 1, 8, 9, 10


class WebSocket:
    """A client connection to `ws://host:port/path` (no TLS, as DevTools needs)."""

    def __init__(self, host: str, port: int, path: str, timeout: float = 10.0) -> None:
        self._sock = socket.create_connection((host, port), timeout=timeout)
        self._pending = b""
        key = base64.b64encode(os.urandom(16)).decode()
        request = (
            f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self._sock.sendall(request.encode())
        head = b""
        while not head.endswith(b"\r\n\r\n"):
            head += self._read_exact(1)
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise SmokeError(
                f"WebSocket upgrade refused: {head.decode(errors='replace')}"
            )

    def _read_exact(self, count: int) -> bytes:
        data = self._pending[:count]
        self._pending = self._pending[count:]
        while len(data) < count:
            chunk = self._sock.recv(count - len(data))
            if not chunk:
                raise SmokeError("The browser closed the DevTools connection.")
            data += chunk
        return data

    def send(self, text: str) -> None:
        self._sock.sendall(encode_frame(OP_TEXT, text.encode(), os.urandom(4)))

    def _peek(self, timeout: float) -> bool:
        """Waits up to `timeout` for the first byte of a frame (kept for the next read)."""
        self._sock.settimeout(timeout)
        try:
            self._pending = self._sock.recv(1)
        except TimeoutError:
            return False
        if not self._pending:
            raise SmokeError("The browser closed the DevTools connection.")
        return True

    def receive(self, timeout: float) -> str | None:
        """The next text message, or None if none starts within `timeout` seconds.
        A message already started is read to its end."""
        if not self._pending and not self._peek(timeout):
            return None
        self._sock.settimeout(10.0)
        buffer = b""
        while True:
            final, opcode, payload = read_frame(self._read_exact)
            if opcode == OP_PING:
                self._sock.sendall(encode_frame(OP_PONG, payload, os.urandom(4)))
            elif opcode == OP_CLOSE:
                raise SmokeError("The browser closed the DevTools connection.")
            elif opcode in (OP_TEXT, OP_CONTINUATION):
                buffer += payload
                if final:
                    return buffer.decode()

    def close(self) -> None:
        self._sock.close()


# --- Chrome DevTools protocol ------------------------------------------------------------


class Cdp:
    """Calls DevTools methods on one page and collects its events."""

    def __init__(self, ws: WebSocket) -> None:
        self._ws = ws
        self._next_id = 0
        self.events: list[dict] = []

    def close(self) -> None:
        self._ws.close()

    def _store(self, text: str) -> dict:
        message = json.loads(text)
        if "method" in message:
            self.events.append(message)
        return message

    def call(self, method: str, **params: object) -> dict:
        self._next_id += 1
        call_id = self._next_id
        self._ws.send(json.dumps({"id": call_id, "method": method, "params": params}))
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            text = self._ws.receive(1.0)
            if text is None:
                continue
            message = self._store(text)
            if message.get("id") == call_id:
                if "error" in message:
                    raise SmokeError(f"{method} failed: {message['error']}")
                result: dict = message.get("result", {})
                return result
        raise SmokeError(f"{method}: no answer from the browser")

    def pump(self, seconds: float) -> None:
        """Collects events for up to `seconds`."""
        text = self._ws.receive(seconds)
        if text is not None:
            self._store(text)

    def take_events(self) -> list[dict]:
        events, self.events = self.events, []
        return events


def console_lines(events: list[dict]) -> list[str]:
    """The console output in DevTools `events` (console calls, logged errors, thrown
    exceptions) as text lines."""
    lines: list[str] = []
    for event in events:
        params = event.get("params", {})
        if event["method"] == "Runtime.consoleAPICalled":
            args = params.get("args", [])
            text = " ".join(str(a.get("value", a.get("description", ""))) for a in args)
            lines.append(f"[{params.get('type', 'log')}] {text}")
        elif event["method"] == "Log.entryAdded":
            entry = params.get("entry", {})
            lines.append(f"[{entry.get('level', 'log')}] {entry.get('text', '')}")
        elif event["method"] == "Runtime.exceptionThrown":
            details = params.get("exceptionDetails", {})
            description = details.get("exception", {}).get("description", "")
            lines.append(f"[exception] {description or details.get('text', '')}")
    return lines


# --- The verdict -------------------------------------------------------------------------


@dataclass
class PageState:
    """What one poll of the page saw."""

    running: bool = False
    infobox: str = ""
    body: str = ""


def parse_state(raw: str) -> PageState:
    data = json.loads(raw)
    return PageState(bool(data["running"]), str(data["infobox"]), str(data["body"]))


def find_failure(state: PageState, console: list[str]) -> str | None:
    """Why the game can't run, or None while there is no sign of failure."""
    shown = f"{state.infobox}\n{state.body}"
    for text in FAILURE_TEXTS:
        if text in shown:
            return f'The page says "{text}".'
    for line in console:
        if TRACEBACK_TEXT in line:
            return "A Python traceback is in the console."
    return None


@dataclass
class Outcome:
    ok: bool
    reason: str
    console: list[str] = field(default_factory=list)
    screenshot: bytes = b""


# --- Serving the bundle and running Chrome -----------------------------------------------


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        pass


@contextmanager
def serve(bundle: Path) -> Iterator[int]:
    """Serves `bundle` on 127.0.0.1 (a free port, yielded) until the block ends."""
    handler = functools.partial(_QuietHandler, directory=str(bundle))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def find_chrome(explicit: str | None = None) -> str:
    """The Chrome or Chromium executable: `explicit`, `$CHROME_BIN`, then the usual names
    and install folders. SmokeError if there is none."""
    candidates = [explicit or os.environ.get("CHROME_BIN", "")]
    candidates += [shutil.which(name) or "" for name in CHROME_NAMES]
    candidates += list(CHROME_PATHS)
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    raise SmokeError(
        "No Chrome or Chromium found. Install one, or pass --chrome PATH (or set CHROME_BIN)."
    )


@contextmanager
def launch_chrome(chrome: str, no_sandbox: bool) -> Iterator[int]:
    """Starts headless Chrome with a throwaway profile; yields its DevTools port."""
    profile = Path(tempfile.mkdtemp(prefix="pygamine-smoke-"))
    args = [
        chrome,
        "--headless=new",
        "--remote-debugging-port=0",
        f"--user-data-dir={profile}",
        "--window-size=960,540",
        "--no-first-run",
        "--no-default-browser-check",
        "--mute-audio",
        "about:blank",
    ]
    if no_sandbox:
        args.append("--no-sandbox")
    process = subprocess.Popen(
        args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    try:
        yield _wait_for_port(profile, process)
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        shutil.rmtree(profile, ignore_errors=True)


def _wait_for_port(profile: Path, process: subprocess.Popen[bytes]) -> int:
    port_file = profile / "DevToolsActivePort"
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise SmokeError(
                f"Chrome exited with code {process.returncode} before it was ready "
                "(on Linux CI, try --no-sandbox)."
            )
        if port_file.is_file():
            first_line = port_file.read_text().splitlines()
            if first_line and first_line[0].isdigit():
                return int(first_line[0])
        time.sleep(0.1)
    raise SmokeError("Chrome did not open its DevTools port within 30 s.")


def open_page(port: int) -> Cdp:
    """Connects to the page Chrome opened (about:blank) and enables its event streams."""
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        connection.request("GET", "/json/list")
        pages = [t for t in json.load(connection.getresponse()) if t["type"] == "page"]
        connection.close()
        if pages:
            path = "/" + pages[0]["webSocketDebuggerUrl"].split("/", 3)[3]
            cdp = Cdp(WebSocket("127.0.0.1", port, path))
            for domain in ("Page", "Runtime", "Log"):
                cdp.call(f"{domain}.enable")
            return cdp
        time.sleep(0.2)
    raise SmokeError("Chrome has no page to test.")


# --- The test ----------------------------------------------------------------------------


def _poll(cdp: Cdp) -> PageState | None:
    """The page's state, or None while it can't be read (e.g. during navigation)."""
    try:
        result = cdp.call("Runtime.evaluate", expression=STATE_JS, returnByValue=True)
        return parse_state(result["result"]["value"])
    except (SmokeError, KeyError, TypeError, json.JSONDecodeError):
        return None


def _click(cdp: Cdp) -> None:
    """A real left click in the middle of the page: pygbag's "CLICK TO PLAY" needs one."""
    for kind in ("mousePressed", "mouseReleased"):
        cdp.call(
            "Input.dispatchMouseEvent",
            type=kind,
            x=480,
            y=270,
            button="left",
            clickCount=1,
        )


def _screenshot(cdp: Cdp) -> bytes:
    try:
        return base64.b64decode(
            cdp.call("Page.captureScreenshot", format="png")["data"]
        )
    except (SmokeError, KeyError):
        return b""


def _step(cdp: Cdp, console: list[str]) -> tuple[PageState | None, str | None]:
    """One poll: collects console output, reads the page, looks for a failure."""
    cdp.pump(0.25)
    console += console_lines(cdp.take_events())
    state = _poll(cdp)
    return state, (find_failure(state, console) if state else None)


def run_page(cdp: Cdp, url: str, timeout: float, settle: float) -> Outcome:
    """Opens `url`, clicks through the prompt and judges the game. Never raises for a
    failing game: that is a failed Outcome."""
    console: list[str] = []
    cdp.call("Page.navigate", url=url)
    deadline = time.monotonic() + timeout
    running_since: float | None = None
    last_click = 0.0
    state = PageState()
    while time.monotonic() < deadline:
        polled, failure = _step(cdp, console)
        if failure:
            return Outcome(False, failure, console, _screenshot(cdp))
        if polled is None:
            continue
        state = polled
        now = time.monotonic()
        if state.running and running_since is None:
            running_since = now
        if running_since is not None and now - running_since >= settle:
            return Outcome(True, "The game is running.", console, _screenshot(cdp))
        if CLICK_PROMPT in state.infobox and now - last_click > 2:
            last_click = now
            _click(cdp)
    shown = (state.infobox or state.body).strip()[:200]
    reason = f'Timed out after {timeout:g} s; the page shows "{shown}" (pygbag needs the network).'
    return Outcome(False, reason, console, _screenshot(cdp))


def smoke(
    bundle: Path,
    *,
    chrome: str,
    timeout: float = DEFAULT_TIMEOUT,
    settle: float = DEFAULT_SETTLE,
    no_sandbox: bool = False,
) -> Outcome:
    """Starts `bundle` in headless Chrome and returns the verdict."""
    with serve(bundle) as http_port, launch_chrome(chrome, no_sandbox) as port:
        cdp = open_page(port)
        try:
            return run_page(cdp, f"http://127.0.0.1:{http_port}/", timeout, settle)
        finally:
            cdp.close()


def check_bundle(bundle: Path) -> None:
    """SmokeError unless `bundle` looks like a pygbag build."""
    if not bundle.is_dir():
        raise SmokeError(
            f"{bundle} is not a folder: build the game first "
            "(`uv run python scripts/build_web.py`)."
        )
    if not (bundle / "index.html").is_file():
        raise SmokeError(f"{bundle} has no index.html: it is not a finished web build.")


def save_results(out: Path, outcome: Outcome) -> None:
    """Writes `console.log` and `screenshot.png` to `out`, replacing earlier ones."""
    out.mkdir(parents=True, exist_ok=True)
    verdict = "PASS" if outcome.ok else "FAIL"
    header = f"# {verdict}: {outcome.reason}\n"
    (out / "console.log").write_text(
        header + "\n".join(outcome.console) + "\n", "utf-8"
    )
    shot = out / "screenshot.png"
    shot.unlink(missing_ok=True)
    if outcome.screenshot:
        shot.write_bytes(outcome.screenshot)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--bundle", type=Path, default=Path("build/web"))
    parser.add_argument("--out", type=Path, default=Path("build/web-smoke"))
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    parser.add_argument("--settle", type=float, default=DEFAULT_SETTLE)
    parser.add_argument("--chrome", help="Chrome or Chromium executable")
    parser.add_argument(
        "--no-sandbox",
        action="store_true",
        help="pass --no-sandbox to Chrome (CI containers and recent Ubuntu runners)",
    )
    args = parser.parse_args(argv)
    if args.timeout <= 0 or args.settle < 0:
        parser.error("--timeout must be positive and --settle not negative")
    try:
        check_bundle(args.bundle)
        chrome = find_chrome(args.chrome)
        outcome = smoke(
            args.bundle,
            chrome=chrome,
            timeout=args.timeout,
            settle=args.settle,
            no_sandbox=args.no_sandbox,
        )
    except SmokeError as error:
        print(f"web_smoke: {error}", file=sys.stderr)
        return 2
    save_results(args.out, outcome)
    print(f"web_smoke: {'PASS' if outcome.ok else 'FAIL'}: {outcome.reason}")
    print(f"web_smoke: console log and screenshot are in {args.out}")
    return 0 if outcome.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
