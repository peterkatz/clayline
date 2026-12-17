"""Exercise the standalone client against private temporary Unix sockets only."""

import base64
import io
import json
import socketserver
import tempfile
import threading
from collections import deque
from contextlib import contextmanager
from pathlib import Path

import pytest


@pytest.fixture
def client(monkeypatch):
    # A directly distributed copy needs no slicing dependencies.
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "src" / "clayline"))
    import studio_cli

    # Darwin limits Unix socket paths to 103 bytes.
    with tempfile.TemporaryDirectory(dir="/tmp") as home:
        monkeypatch.setenv("HOME", home)
        directory = Path(home, "Library/Application Support/Clayline/Automation")
        directory.mkdir(mode=0o700, parents=True)
        assert studio_cli._directory() == directory
        yield studio_cli


@pytest.fixture
def command(client, capsys):
    def call(*args, error=None):
        status = client.main(list(args))
        out, err = capsys.readouterr()
        if error is not None:
            assert status == 1 and not out and error in err, (status, out, err)
            return None
        assert status == 0 and not err, err
        return json.loads(out)

    return call


@contextmanager
def _session(client, pid=101):
    path = client._directory() / f"{pid}.sock"
    requests = []
    replies = deque()

    class Studio(socketserver.StreamRequestHandler):
        def handle(self):
            line = self.rfile.readline()
            assert line.endswith(b"\n")
            requests.append(json.loads(line))
            reply = replies.popleft() if replies else {"ok": True, "busy": False}
            if isinstance(reply, bytes):
                self.wfile.write(reply)
            else:
                self.wfile.write(json.dumps(reply).encode() + b"\n")

    with socketserver.UnixStreamServer(str(path), Studio) as server:
        path.chmod(0o600)
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            yield requests, replies
        finally:
            server.shutdown()
            thread.join()


def test_only_one_responsive_studio_is_chosen_automatically(client, command):
    assert command("sessions")["sessions"] == []
    command("slice", error="No responsive")
    with _session(client) as (first, _):
        assert command("studio")["pid"] == 101
        with _session(client, 202) as (second, _):
            assert [s["pid"] for s in command("sessions")["sessions"]] == [101, 202]
            command("slice", error="--pid")
            assert all(req == {"action": "inspect"} for req in first + second)
            command("slice", "--pid", "202")
            assert second[-1] == {"action": "slice"}
        # PID 202 left a socket behind. Its file must not block selection.
        command("stop")
        assert first[-1] == {"action": "stop"}
        assert (client._directory() / "202.sock").exists()


def test_slow_studio_never_redirects_an_edit(client, command, monkeypatch):
    exchange = client._exchange

    def slow(path, request, timeout):
        if path.stem == "202":
            raise TimeoutError("Busy")
        return exchange(path, request, timeout)

    monkeypatch.setattr(client, "_exchange", slow)
    with _session(client) as (requests, _), _session(client, 202):
        assert [s["pid"] for s in command("sessions")["sessions"]] == [101]
        command("slice", error="--pid")
        assert all(req == {"action": "inspect"} for req in requests)
        command("slice", "--pid", "101")
        assert requests[-1] == {"action": "slice"}


def test_insecure_permissions_and_symlinks_refuse_all_requests(client, command):
    with _session(client) as (requests, _):
        path = client._directory() / "101.sock"
        path.chmod(0o666)
        command("--pid", "101", "inspect", error="private")
        path.chmod(0o600)
        path.with_name("202.sock").symlink_to(path)
        command("--pid", "202", "inspect", error="private")
        path.parent.chmod(0o755)
        command("--pid", "101", "settings", error="private")
        assert not requests


def test_editing_controls_moves_and_json_input(client, command, tmp_path, monkeypatch):
    with _session(client) as (requests, _):
        selected = ["--pid", "101"]
        command(*selected, "controls", "rotate")
        command(*selected, "set", "weaveRotate", "-12.5")
        command(*selected, "set", "weaveRangeEnabled", "false")
        command(*selected, "set", "profile", "potterbot-xl")
        command(*selected, "click", "option")
        command(*selected, "mode", "weave")
        command(*selected, "moves")
        command(*selected, "moves", "--start", "4", "--count", "5", "--layer", "2", "--floor-only")
        patch = tmp_path / "patch.json"
        patch.write_text('{"placement":{"scale":1.2}}')
        command(*selected, "configure", f"@{patch}")
        command(*selected, "shape", '{"footprint":"circle"}', "--replace")
        monkeypatch.setattr("sys.stdin", io.StringIO('{"action":"undo"}'))
        command(*selected, "request")
        command(*selected, "configure", "[]", error="JSON object")
        command(*selected, "request", "{}", error="action")
        assert requests == [
            {"action": "controls", "filter": "rotate"},
            {"action": "set", "id": "weaveRotate", "value": -12.5},
            {"action": "set", "id": "weaveRangeEnabled", "value": False},
            {"action": "set", "id": "profile", "value": "potterbot-xl"},
            {"action": "click", "id": "option"},
            {"action": "mode", "mode": "weave"},
            {"action": "moves", "start": 1, "count": 200, "floor_only": False},
            {"action": "moves", "start": 4, "count": 5, "layer": 2, "floor_only": True},
            {"action": "configure", "patch": {"placement": {"scale": 1.2}}},
            {"action": "shape", "spec": {"footprint": "circle"}, "replace": True},
            {"action": "undo"},
        ]


def test_open_uses_only_the_basename_and_output_is_explicit(client, command, tmp_path):
    with _session(client) as (requests, replies):
        selected = ["--pid", "101"]
        source = tmp_path / "café.obj"
        source.write_bytes(b"\x00\xff")
        encoded = base64.b64encode(source.read_bytes()).decode()
        command(*selected, "open", str(source))
        command(*selected, "open", str(source), "--replace")
        assert requests == [
            {"action": "open", "name": source.name, "base64": encoded, "replace": replace}
            for replace in (False, True)
        ]
        output = tmp_path / "copy.clayline"
        replies.append({"ok": True, "name": "../unsafe.clayline", "base64": encoded})
        response = command(*selected, "save", "-o", str(output))
        assert output.read_bytes() == source.read_bytes()
        assert response["bytes"] == 2 and "base64" not in response
        command(*selected, "mesh", "-o", str(output), error="--force")
        assert requests[-1] == {"action": "save"}
        replies.append({"ok": True, "name": "file.obj", "base64": "###"})
        command(*selected, "mesh", "-o", str(output), "--force", error="ERROR")
        assert output.read_bytes() == source.read_bytes()
        replies.append({"ok": True, "name": "job.gcode", "text": "G1 X1 Y2\n"})
        command(*selected, "gcode", "--output", str(output), "--force")
        assert output.read_bytes() == b"G1 X1 Y2\n"


def test_wait_reports_completion_failure_and_timeout(client, command):
    with _session(client) as (requests, replies):
        busy = {"ok": True, "busy": True}
        replies.append(busy)
        assert command("--pid", "101", "wait")["busy"] is False
        assert requests == [{"action": "inspect"}] * 2
        replies.append({"ok": True, "busy": False, "error": "Slice failed"})
        command("--pid", "101", "wait", error="Slice failed")
        replies.append(busy)
        command("--pid", "101", "wait", "--timeout", "0.05", error="Timed out")
        replies.append({"ok": False, "error": "Save first"})
        command("--pid", "101", "slice", error="Save first")


def test_transport_limits_and_incomplete_messages(client, command, monkeypatch):
    with _session(client) as (requests, replies):
        monkeypatch.setattr(client, "LIMIT", 64)
        command("--pid", "101", "set", "x", "A" * 70, error="exceeds")
        assert not requests
        replies.append({"ok": True, "text": "B" * 70})
        command("--pid", "101", error="exceeds")
        replies.append(b'{"ok":true}')
        command("--pid", "101", error="disconnected")
