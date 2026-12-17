"""Local client for Clayline's running Mac studio. Also usable as a standalone script."""

from __future__ import annotations

import argparse
import base64
import json
import math
import os
import socket
import stat
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

LIMIT = 96 * 1024 * 1024
TIMEOUT = 60.0


def _positive(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return number


def _connection_options(parser: argparse.ArgumentParser) -> None:
    # Accept connection options before or after the action without resetting them.
    parser.add_argument(
        "--pid", type=_positive, default=argparse.SUPPRESS, help="choose a PID from studio sessions"
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=argparse.SUPPRESS,
        metavar="SECONDS",
        help="maximum time for a request or wait (default 60 seconds)",
    )


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.description = "Control the running Clayline Mac studio. Defaults to inspect."
    _connection_options(parser)
    commands = parser.add_subparsers(dest="studio_action")

    def action(name: str, help_text: str) -> argparse.ArgumentParser:
        command = commands.add_parser(name, help=help_text, description=help_text)
        _connection_options(command)
        return command

    action("sessions", "list responsive studio sessions and their PIDs")
    action("inspect", "show the current document, status and available actions")
    action("settings", "read the current project settings")
    controls = action("controls", "list studio controls, optionally filtered by name")
    group = controls.add_mutually_exclusive_group()
    group.add_argument("filter", nargs="?")
    group.add_argument("--filter", dest="filter_text", metavar="FILTER")
    setting = action("set", "change one control by ID")
    setting.add_argument("id")
    setting.add_argument("value", help="JSON value or plain text")
    action("click", "press a control by ID").add_argument("id")
    action("mode", "switch workspace").add_argument(
        "mode", choices=["draw", "weave", "tessellations"]
    )
    action("undo", "undo one edit")
    action("redo", "redo one edit")
    action("slice", "slice the active project")
    action("stop", "stop the current operation")
    action("wait", "wait for the studio to finish and print the resulting inspection")
    moves = action("moves", "read a page of toolpath moves")
    moves.add_argument("--start", type=_positive, default=1, help="first move, starting at 1")
    moves.add_argument("--count", type=_positive, default=200)
    moves.add_argument("--layer", type=_positive)
    moves.add_argument("--floor-only", action="store_true")
    opening = action("open", "send a local file to the studio")
    opening.add_argument("file", type=Path)
    shape = action("shape", "create a mesh from a Shape Maker specification")
    shape.add_argument("json", nargs="?", default="-", help="JSON object, @file, or - for stdin")
    for command in (opening, shape):
        command.add_argument("--replace", action="store_true", help="allow replacing unsaved work")
    for verb, description in (
        ("save", "save a .clayline copy without marking the open project saved"),
        ("mesh", "copy the original mesh"),
        ("gcode", "export the current finalized G-code"),
    ):
        export = action(verb, description)
        export.add_argument("-o", "--output", required=True, type=Path)
        export.add_argument("--force", action="store_true", help="replace an existing output")
    for verb, description in (
        ("configure", "apply a JSON settings patch"),
        ("request", "send a raw JSON action and return the response"),
    ):
        action(verb, description).add_argument(
            "json", nargs="?", default="-", help="JSON object, @file, or - for stdin (default)"
        )


def _json_object(source: str) -> dict[str, Any]:
    if source == "-":
        source = sys.stdin.read(LIMIT + 1)
    elif source.startswith("@"):
        with Path(source[1:]).expanduser().open(encoding="utf-8") as stream:
            source = stream.read(LIMIT + 1)
    if len(source) > LIMIT:
        raise ValueError("Studio input exceeds 96 MiB")
    parsed = json.loads(source)
    if not isinstance(parsed, dict):
        raise ValueError("Expected a JSON object")
    return parsed


def _request(action: str, args: argparse.Namespace) -> dict[str, Any]:
    request: dict[str, Any] = {"action": action}
    if action == "request":
        request = _json_object(args.json)
        if not isinstance(request.get("action"), str) or not request["action"].strip():
            raise ValueError("A raw request needs an action")
    elif action == "configure":
        request["patch"] = _json_object(args.json)
    elif action == "shape":
        request.update(spec=_json_object(args.json), replace=args.replace)
    elif action == "controls":
        if (query := args.filter_text or args.filter) is not None:
            request["filter"] = query
    elif action == "mode":
        request["mode"] = args.mode
    elif action in ("click", "set"):
        request["id"] = args.id
        if action == "set":
            try:
                request["value"] = json.loads(args.value)
            except json.JSONDecodeError:
                request["value"] = args.value
    elif action == "moves":
        request.update(start=args.start, count=args.count, floor_only=args.floor_only)
        if args.layer is not None:
            request["layer"] = args.layer
    elif action == "open":
        path = args.file.expanduser()
        if not path.is_file():
            raise ValueError(f"Expected a local file at {path}")
        if path.stat().st_size >= LIMIT * 3 // 4:
            raise ValueError("File is too large for a 96 MiB studio request after base64 encoding")
        data = base64.b64encode(path.read_bytes()).decode("ascii")
        request.update(name=path.name, base64=data, replace=args.replace)
    return request


def _directory() -> Path:
    return Path.home() / "Library" / "Application Support" / "Clayline" / "Automation"


def _check_private(path: Path, mode: int) -> None:
    # lstat also rejects symlinks. Never send a document to a public socket.
    info = path.lstat()
    if info.st_uid != os.geteuid() or info.st_mode != mode:
        raise ValueError(f"Expected a private Clayline endpoint owned by this user at {path}")


def _exchange(path: Path, request: dict[str, Any], timeout: float) -> dict[str, Any]:
    _check_private(path.parent, stat.S_IFDIR | 0o700)
    _check_private(path, stat.S_IFSOCK | 0o600)
    message = json.dumps(
        request, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode("utf-8")
    if len(message) > LIMIT:
        raise ValueError("Studio request exceeds 96 MiB")
    deadline = time.monotonic() + timeout
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(timeout)
        client.connect(str(path))
        client.sendall(message)
        client.sendall(b"\n")
        response = bytearray()
        while not response.endswith(b"\n"):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Timed out waiting for the studio")
            client.settimeout(remaining)
            chunk = client.recv(65536)
            if not chunk:
                raise ValueError("The studio disconnected before completing its response")
            if len(response) + len(chunk) > LIMIT + int(chunk.endswith(b"\n")):
                raise ValueError("Studio response exceeds 96 MiB")
            response.extend(chunk)
    result = json.loads(response.decode("utf-8"))
    if not isinstance(result, dict) or not isinstance(result.get("ok"), bool):
        raise ValueError("Invalid response from the studio")
    if not result["ok"]:
        raise ValueError(result.get("error") or "The studio refused the request")
    return result


def _sessions(pid: int | None, timeout: float, *, listing: bool) -> list[dict[str, Any]]:
    directory = _directory()
    try:
        _check_private(directory, stat.S_IFDIR | 0o700)
    except FileNotFoundError:
        return []
    sessions = []
    paths = sorted(
        path
        for path in directory.glob("*.sock")
        if path.stem.isdecimal() and (pid is None or str(pid) == path.stem)
    )
    for path in paths:
        try:
            budget = min(timeout, 2.0) if listing or len(paths) > 1 else timeout
            status = _exchange(path, {"action": "inspect"}, budget)
        except (FileNotFoundError, ConnectionRefusedError):
            # A crash can leave an idle socket. Discovery never removes it.
            continue
        except (OSError, ValueError) as exc:
            # A slow or busy window must never redirect an edit to another
            # window. Only the explicit session listing is best-effort.
            if not listing:
                raise ValueError(
                    f"Could not inspect studio {path.stem}. Choose --pid explicitly. {exc}"
                ) from exc
            continue
        sessions.append({**status, "pid": int(path.stem)})
    return sessions


def _wait(path: Path, timeout: float) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while (remaining := deadline - time.monotonic()) > 0:
        result = _exchange(path, {"action": "inspect"}, remaining)
        if result.get("error"):
            raise ValueError(result["error"])
        if not isinstance(result.get("busy"), bool):
            raise ValueError("The studio did not report whether it is busy")
        if not result["busy"]:
            return result
        time.sleep(min(0.35, max(0, deadline - time.monotonic())))
    raise TimeoutError("Timed out waiting for the studio to finish")


def _write_copy(result: dict[str, Any], path: Path, force: bool) -> dict[str, Any]:
    if not isinstance(result.get("name"), str):
        raise ValueError("The studio returned no filename")
    if isinstance(result.get("base64"), str):
        data = base64.b64decode(result["base64"], validate=True)
    elif isinstance(result.get("text"), str):
        data = result["text"].encode("utf-8")
    else:
        raise ValueError("The studio returned no file")
    # Neither a bad download nor a failed write can truncate an existing file.
    if force:
        with tempfile.TemporaryDirectory(dir=path.parent) as temp:
            staged = Path(temp) / "copy"
            staged.write_bytes(data)
            staged.replace(path)
    else:
        # Printer cards often use filesystems without hard links.
        with path.open("xb") as target:
            target.write(data)
    return {"ok": True, "name": result["name"], "output": str(path), "bytes": len(data)}


def _execute(args: argparse.Namespace) -> dict[str, Any]:
    action = args.studio_action or "inspect"
    pid = getattr(args, "pid", None)
    timeout = getattr(args, "timeout", TIMEOUT)
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("--timeout must be a finite positive number")
    if action == "sessions" or pid is None:
        started = time.monotonic()
        sessions = _sessions(pid, timeout, listing=action == "sessions")
        if action == "sessions":
            return {"ok": True, "sessions": sessions}
        if not sessions:
            raise ValueError("No responsive Clayline studio found. Open the Mac app first.")
        if len(sessions) != 1:
            choices = ", ".join(str(item["pid"]) for item in sessions)
            raise ValueError(f"Several studios are running. Choose --pid from {choices}")
        if action == "inspect":
            return sessions[0]
        if action == "wait":
            timeout -= time.monotonic() - started
        pid = sessions[0]["pid"]
    path = _directory() / f"{pid}.sock"
    if action == "wait":
        return _wait(path, timeout)
    output = args.output.expanduser() if hasattr(args, "output") else None
    if output is not None and not args.force and os.path.lexists(output):
        raise ValueError(f"{output} already exists. Use --force to replace it.")
    result = _exchange(path, _request(action, args), timeout)
    return _write_copy(result, output, args.force) if output is not None else result


def run(args: argparse.Namespace) -> int:
    result = _execute(args)
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    """Run without importing the engine, including from the Mac app bundle."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments[:1] == ["studio"]:
        arguments.pop(0)
    parser = argparse.ArgumentParser(prog="clayline studio")
    add_arguments(parser)
    try:
        return run(parser.parse_args(arguments))
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
