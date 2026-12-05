"""The browser smoke test's parts that run without a browser (ADR 0012)."""

from __future__ import annotations

import json
import socket
import threading
import urllib.request

import pytest

from pygamine import web
from pygamine.devtools import web_smoke
from pygamine.devtools.web_smoke import (
    Outcome,
    PageState,
    SmokeError,
    WebSocket,
    check_bundle,
    console_lines,
    encode_frame,
    find_chrome,
    find_failure,
    parse_state,
    read_frame,
    save_results,
    serve,
)
from test_application import _TrackedApp

MASK = b"\x01\x02\x03\x04"


def _reader(data: bytes):
    chunks = [data]

    def read_exact(count: int) -> bytes:
        taken, chunks[0] = chunks[0][:count], chunks[0][count:]
        assert len(taken) == count
        return taken

    return read_exact


@pytest.mark.parametrize("size", [0, 5, 125, 126, 300, 70000])
def test_frames_survive_masking_at_every_length_class(size):
    payload = bytes(i % 251 for i in range(size))
    frame = encode_frame(web_smoke.OP_TEXT, payload, MASK)
    assert read_frame(_reader(frame)) == (True, web_smoke.OP_TEXT, payload)


def test_server_frames_are_unmasked():
    assert read_frame(_reader(b"\x81\x02hi")) == (True, web_smoke.OP_TEXT, b"hi")


def _server_frame(opcode: int, payload: bytes, final: bool = True) -> bytes:
    return bytes([(0x80 if final else 0) | opcode, len(payload)]) + payload


def _fake_devtools(
    listener: socket.socket, script: list[bytes], seen: list[bytes], expect: int = 1
):
    """Accepts one client, completes the upgrade, sends `script`, records what it got."""
    conn, _ = listener.accept()
    request = b""
    while not request.endswith(b"\r\n\r\n"):
        request += conn.recv(1)
    seen.append(request)
    conn.sendall(b"HTTP/1.1 101 Switching Protocols\r\n\r\n")
    for part in script:
        conn.sendall(part)
    received = b""
    while len(received) < expect:
        chunk = conn.recv(4096)
        if not chunk:
            break
        received += chunk
    seen.append(received)
    conn.close()


def test_websocket_reads_fragments_answers_pings_and_sends_masked_text():
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    seen: list[bytes] = []
    script = [
        _server_frame(web_smoke.OP_PING, b"x"),
        _server_frame(web_smoke.OP_TEXT, b"hel", final=False),
        _server_frame(web_smoke.OP_CONTINUATION, b"lo"),
    ]
    thread = threading.Thread(target=_fake_devtools, args=(listener, script, seen, 15))
    thread.start()
    ws = WebSocket("127.0.0.1", listener.getsockname()[1], "/devtools/page/1")
    assert ws.receive(5) == "hello"
    ws.send("{}")
    thread.join(5)
    ws.close()
    listener.close()
    assert seen[0].startswith(b"GET /devtools/page/1 HTTP/1.1")
    # The pong (masked, unmasked by read_frame) and the text frame arrive in order.
    reader = _reader(seen[1])
    assert read_frame(reader) == (True, web_smoke.OP_PONG, b"x")
    assert read_frame(reader) == (True, web_smoke.OP_TEXT, b"{}")


def test_websocket_receive_times_out_without_a_message():
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    thread = threading.Thread(target=_fake_devtools, args=(listener, [], []))
    thread.start()
    ws = WebSocket("127.0.0.1", listener.getsockname()[1], "/")
    assert ws.receive(0.05) is None
    ws.close()
    thread.join(5)
    listener.close()


def test_console_lines_cover_console_log_entries_and_exceptions():
    events = [
        {
            "method": "Runtime.consoleAPICalled",
            "params": {"type": "log", "args": [{"value": "a"}, {"value": 2}]},
        },
        {
            "method": "Log.entryAdded",
            "params": {"entry": {"level": "error", "text": "boom"}},
        },
        {
            "method": "Runtime.exceptionThrown",
            "params": {"exceptionDetails": {"exception": {"description": "Err"}}},
        },
        {"method": "Page.loadEventFired", "params": {}},
    ]
    assert console_lines(events) == ["[log] a 2", "[error] boom", "[exception] Err"]


@pytest.mark.parametrize(
    "state",
    [
        PageState(infobox="DOWNLOAD FAILED. Please reload to try again."),
        PageState(body="Logic Games could not start.\n\nTraceback"),
        PageState(body="Logic Games archive could not load: boom"),
    ],
)
def test_loader_error_text_is_a_failure(state):
    assert find_failure(state, []) is not None


def test_a_traceback_in_the_console_is_a_failure():
    line = "[log] Traceback (most recent call last):"
    assert "traceback" in (find_failure(PageState(), [line]) or "").lower()


def test_loading_and_the_prompt_are_not_failures():
    assert (
        find_failure(PageState(infobox="CLICK TO PLAY", body="Downloading..."), [])
        is None
    )


def test_parse_state_reads_the_poll_script_result():
    raw = json.dumps({"running": True, "infobox": "i", "body": "b"})
    assert parse_state(raw) == PageState(True, "i", "b")


def test_the_poll_script_reads_the_flag_the_engine_sets():
    assert f"window.{web.RUNNING_FLAG}" in web_smoke.STATE_JS


def test_check_bundle_names_the_missing_part(tmp_path):
    with pytest.raises(SmokeError, match="build the game first"):
        check_bundle(tmp_path / "nope")
    with pytest.raises(SmokeError, match="no index.html"):
        check_bundle(tmp_path)
    (tmp_path / "index.html").write_text("x")
    check_bundle(tmp_path)


def test_find_chrome_takes_an_explicit_file_and_rejects_a_missing_one(
    tmp_path, monkeypatch
):
    exe = tmp_path / "chrome"
    exe.write_text("")
    assert find_chrome(str(exe)) == str(exe)
    monkeypatch.setattr(web_smoke.shutil, "which", lambda name: None)
    monkeypatch.setattr(web_smoke, "CHROME_PATHS", ())
    monkeypatch.delenv("CHROME_BIN", raising=False)
    with pytest.raises(SmokeError, match="--chrome"):
        find_chrome(str(tmp_path / "missing"))


def test_find_chrome_reads_chrome_bin(tmp_path, monkeypatch):
    exe = tmp_path / "chromium"
    exe.write_text("")
    monkeypatch.setenv("CHROME_BIN", str(exe))
    assert find_chrome() == str(exe)


def test_serve_hands_out_the_bundle_on_loopback(tmp_path):
    (tmp_path / "index.html").write_text("hello")
    (tmp_path / "game.wasm").write_bytes(b"\0asm")
    with serve(tmp_path) as port:
        base = f"http://127.0.0.1:{port}"
        assert urllib.request.urlopen(f"{base}/").read() == b"hello"
        reply = urllib.request.urlopen(f"{base}/game.wasm")
        assert reply.headers["Content-Type"] == "application/wasm"


def test_save_results_replaces_old_files(tmp_path):
    out = tmp_path / "out"
    png = b"\x89PNG"
    save_results(out, Outcome(False, "why", ["[log] x"], png))
    assert (out / "console.log").read_text("utf-8") == "# FAIL: why\n[log] x\n"
    assert (out / "screenshot.png").read_bytes() == png
    save_results(out, Outcome(True, "ok", [], b""))
    assert (out / "console.log").read_text("utf-8").startswith("# PASS: ok")
    assert not (out / "screenshot.png").exists()


def test_main_exits_2_without_a_bundle_and_starts_no_browser(tmp_path, capsys):
    assert web_smoke.main(["--bundle", str(tmp_path / "nope")]) == 2
    assert "build the game first" in capsys.readouterr().err


def test_main_exits_1_on_a_failed_run_and_saves_the_evidence(
    tmp_path, monkeypatch, capsys
):
    (tmp_path / "index.html").write_text("x")
    outcome = Outcome(False, 'The page says "could not start".', ["[log] t"], b"png")
    monkeypatch.setattr(web_smoke, "find_chrome", lambda explicit=None: "chrome")
    monkeypatch.setattr(web_smoke, "smoke", lambda *a, **k: outcome)
    out = tmp_path / "out"
    assert web_smoke.main(["--bundle", str(tmp_path), "--out", str(out)]) == 1
    assert (out / "screenshot.png").read_bytes() == b"png"
    assert "FAIL" in capsys.readouterr().out


def test_main_rejects_a_zero_timeout(tmp_path):
    with pytest.raises(SystemExit):
        web_smoke.main(["--timeout", "0"])


# --- The engine side of the signal -----------------------------------------------------


def test_announce_running_sets_the_page_flag_and_prints(browser, capsys):
    web.announce_running()
    assert getattr(browser, web.RUNNING_FLAG) is True
    assert web.RUNNING_LINE in capsys.readouterr().out


def test_the_first_web_frame_announces_once(browser, capsys):
    app = _TrackedApp()
    assert not hasattr(browser, web.RUNNING_FLAG)
    app._frame()
    assert getattr(browser, web.RUNNING_FLAG) is True
    capsys.readouterr()
    app._frame()
    assert web.RUNNING_LINE not in capsys.readouterr().out


def test_a_desktop_frame_does_not_announce(monkeypatch):
    called = []
    monkeypatch.setattr(web, "announce_running", lambda: called.append(1))
    _TrackedApp()._frame()
    assert called == []
