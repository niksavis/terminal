from __future__ import annotations

import argparse
import errno
import importlib.util
import json
import mimetypes
import os
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

_HERE = Path(__file__).resolve().parent


def _load(file_name: str, module_name: str) -> Any:

    cached = sys.modules.get(module_name)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(module_name, _HERE / file_name)
    if spec is None or spec.loader is None:
        raise ImportError(f"the board kit's {file_name} is missing from beside server.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


routes = _load("routes.py", "basicly_board_kit_routes")
framing = _load("framing.py", "basicly_board_kit_framing")
reload = _load("reload.py", "basicly_board_kit_reload")
refresh = _load("refresh.py", "basicly_board_kit_refresh")
RequestError = routes.RequestError
tracker_cli = routes.tracker_cli
API = routes.API
SWITCH_INTERVAL_S = 0.001
LISTEN_BACKLOG = 64


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
SCHEMA = "basicly.tracker.api.v1"
WEB_DIR = _HERE / "web"
LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})
MAX_PORT = 65535
WINSOCK_ADDRESS_IN_USE = 10048
ADDRESS_IN_USE = frozenset({errno.EADDRINUSE, WINSOCK_ADDRESS_IN_USE})
EXIT_PORT_IN_USE = 1
KIT_MODULES = ("basicly_tracker_kit_", "basicly_board_kit_")
NAMED_CHANGES = 3
JSON_TYPE = "application/json"
MAX_BODY_BYTES = framing.MAX_BODY_BYTES

ENDPOINTS = (
    "GET  /api/v1/version",
    "GET  /api/v1/ready?limit=N",
    "GET  /api/v1/blocked",
    "GET  /api/v1/stats",
    "GET  /api/v1/fields",
    "GET  /api/v1/refine",
    "GET  /api/v1/scaffold?type=T",
    "GET  /api/v1/records?status=S&limit=N&query=TEXT&summary=1",
    "GET  /api/v1/search?query=WORDS",
    "GET  /api/v1/records/<id>",
    "GET  /api/v1/records/<id>/dor",
    "POST /api/v1/records  {title, description, acceptance, requirements, fields, parent, prefix}",
    "PATCH /api/v1/records/<id>  {title, description, acceptance, requirements, fields, status, "
    "add_labels, remove_labels}",
    "POST /api/v1/records/<id>/comments  {text}",
    "POST /api/v1/records/<id>/review  {evidence}",
    "POST /api/v1/records/<id>/confirm  {evidence}",
    "POST /api/v1/records/<id>/close  {reason, resolution}",
    "POST /api/v1/records/<id>/deps  {target, type}",
    "POST /api/v1/records/<id>/undep  {target, type}",
    "POST /api/v1/records/<id>/assign  {to, take}",
    "POST /api/v1/records/<id>/claim  {to, take}",
    "POST /api/v1/records/<id>/unassign  {}",
)


def api_index(ledger: Path) -> dict:

    commands = tracker_cli().commands
    return {
        "schema": SCHEMA,
        "endpoints": list(ENDPOINTS),
        "holder": commands.holders.default_holder(ledger, os.environ),
        "repository": commands.git_layout.checkout_name(ledger),
        "edge_types": sorted(commands.differential.DEFAULT_VOCABULARY.edge_types),
        "record_types": list(commands.values.record_types.RECORD_TYPES),
        "child_types": {
            parent: list(children)
            for parent, children in commands.values.record_types.CHILD_TYPES.items()
        },
    }


def api_version(ledger: Path) -> dict:

    ledger = tracker_cli().vault_cli.read_ledger(ledger, time.time)
    stamps = []
    for path in tracker_cli().events.ledger_paths(ledger):
        try:
            held = path.stat()
        except OSError:
            continue
        stamps.append((path.name, held.st_size, held.st_mtime_ns))
    return {"schema": SCHEMA, "version": format(hash(tuple(stamps)) & (2**64 - 1), "016x")}


def answer(argv: list, redact: Callable[[str], str] | None, *, read: bool = False) -> tuple:

    cli = tracker_cli()
    try:
        args = cli.arguments.parser().parse_args(argv)
    except SystemExit:
        raise routes.refuse(f"the kit could not parse {argv[0]} with these values") from None
    code, report = cli.invoke(args, redact)
    if code == cli.EXIT_OK:
        created = args.command in ("create", "child")
        return (HTTPStatus.CREATED if created else HTTPStatus.OK), report
    missing = report.get("found") is False
    if missing:
        return HTTPStatus.NOT_FOUND, report
    verdict = read and not isinstance(report.get("refused"), str)
    return (HTTPStatus.OK if verdict else HTTPStatus.UNPROCESSABLE_ENTITY), report


def loaded_kit_files() -> tuple[Path, ...]:

    tracker_cli()
    files = {Path(__file__).resolve()}
    for name, module in list(sys.modules.items()):
        where = getattr(module, "__file__", None)
        if name.startswith(KIT_MODULES) and where:
            files.add(Path(where).resolve())
    return tuple(sorted(files))


kit_stamps = reload.kit_stamps


class LoadedKit:
    def __init__(self, restart: str) -> None:
        self.files = loaded_kit_files()
        self.stamps = kit_stamps(self.files)
        self.started = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())
        self.restart = restart

    def refuse_a_changed_kit(self) -> None:

        now = kit_stamps(self.files)
        if len(self.files) != len(self.stamps) or len(self.stamps) != len(now):
            raise ValueError("the loaded kit stamp counts do not match its files")
        changed = [
            f"{path.parent.name}/{path.name}"
            for index, path in enumerate(self.files)
            if self.stamps[index] != now[index]
        ]
        if not changed:
            return
        named = ", ".join(changed[:NAMED_CHANGES])
        more = len(changed) - NAMED_CHANGES
        named += f" and {more} more" if more > 0 else ""
        raise routes.refuse(
            f"the kit files changed on disk since this server started at {self.started} "
            f"({named}), and this server still runs the old kit; stop it and start it again "
            f"with `{self.restart}`",
            HTTPStatus.SERVICE_UNAVAILABLE,
        )


def _host_of(header: str) -> str:
    if header.startswith("["):
        return header[1:].partition("]")[0]
    return header.rpartition(":")[0] if header.count(":") == 1 else header


class Handler(BaseHTTPRequestHandler):
    ledger: Path = Path()
    web: Path = WEB_DIR
    bound: str = "127.0.0.1"
    redact: Any = None
    views: Any = None
    kit: LoadedKit

    def _send(self, status: HTTPStatus, body: bytes, kind: str) -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError) as error:
            closed = "the client closed the connection before %s answered: %s"
            self.log_message(closed, self.path, error)

    def _json(self, status: HTTPStatus, report: dict) -> None:
        self._send(status, refresh.encoded(report), f"{JSON_TYPE}; charset=utf-8")

    def _trusted(self) -> None:

        host = _host_of(self.headers.get("Host", ""))
        if host not in LOOPBACK and host != self.bound:
            raise routes.refuse(f"Host {host!r} is not this server", HTTPStatus.FORBIDDEN)
        origin = self.headers.get("Origin")
        if origin is not None and urlsplit(origin).hostname not in {host, *LOOPBACK}:
            raise routes.refuse(f"Origin {origin!r} may not write here", HTTPStatus.FORBIDDEN)

    def _body(self) -> object:

        if self.headers.get("Content-Type", "").split(";")[0].strip() != JSON_TYPE:
            raise routes.refuse(f"a write must send Content-Type {JSON_TYPE}")
        try:
            size = framing.content_length(self.headers)
        except framing.FramingError as error:
            self.consumed = True
            self.close_connection = True
            raise routes.refuse(str(error), error.status) from error
        self.consumed = True
        try:
            return json.loads(framing.read_body(self.rfile, size) or b"{}")
        except framing.FramingError as error:
            self.close_connection = True
            raise routes.refuse(str(error), error.status) from error
        except ValueError:
            raise routes.refuse("the body is not JSON") from None

    def _drain(self) -> None:

        if getattr(self, "consumed", False):
            return
        try:
            size = framing.content_length(self.headers)
        except framing.FramingError:
            self.close_connection = True
            self.consumed = True
            return
        if size > 0:
            try:
                framing.read_body(self.rfile, size)
            except framing.FramingError:
                self.close_connection = True
        self.consumed = True

    def _handle(self, method: str) -> None:

        self.connection.settimeout(framing.BODY_TIMEOUT_S)
        split = urlsplit(self.path)
        views = self.views
        current = views.current if views is not None and method == "GET" else None
        served, stored = current if current is not None else (None, {})
        try:
            with tracker_cli().vault_cli.served_view(served):
                self._route(method, split, stored.get(refresh.read_key(split.path, split.query)))
        except RequestError as exc:
            self._drain()
            self._json(exc.status, {"schema": SCHEMA, "refused": str(exc)})

    def _route(self, method: str, split: Any, stored: tuple | None) -> None:

        self._trusted()
        if split.path.rstrip("/") == API or split.path.startswith(API + "/"):
            self.kit.refuse_a_changed_kit()
        if method == "GET" and split.path.rstrip("/") == API:
            self._json(HTTPStatus.OK, api_index(self.ledger))
        elif method == "GET" and split.path.rstrip("/") == API + "/version":
            self._json(HTTPStatus.OK, api_version(self.ledger))
        elif method == "GET" and stored is not None:
            self._send(stored[0], stored[1], f"{JSON_TYPE}; charset=utf-8")
        elif method == "GET" and split.path.startswith(API + "/"):
            argv = routes.read_argv(self.ledger, split.path, parse_qs(split.query))
            self._json(*answer(argv, self.redact, read=True))
        elif split.path.startswith(API + "/"):
            argv = routes.write_argv(self.ledger, method, split.path, self._body())
            written = answer(argv, self.redact)
            if self.views is not None:
                self.views.refresh_after_write()
            self._json(*written)
        elif method == "GET":
            self._static(split.path)
        else:
            raise routes.refuse(f"no {method} at {split.path}", HTTPStatus.METHOD_NOT_ALLOWED)

    def _static(self, path: str) -> None:

        root = self.web.resolve()
        target = (root / unquote(path).lstrip("/")).resolve()
        if target.is_dir():
            target = target / "index.html"
        if root not in target.parents or not target.is_file():
            raise routes.refuse(f"no page at {path}", HTTPStatus.NOT_FOUND)
        kind = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        self._send(HTTPStatus.OK, target.read_bytes(), kind)

    def do_GET(self) -> None:
        self._handle("GET")

    def do_POST(self) -> None:
        self._handle("POST")

    def do_PATCH(self) -> None:
        self._handle("PATCH")


class LookupFreeServer(ThreadingHTTPServer):
    kit: LoadedKit
    views: Any
    request_queue_size = LISTEN_BACKLOG

    def server_bind(self) -> None:
        super(HTTPServer, self).server_bind()


def make_server(  # noqa: PLR0913 - one keyword per fact the handler binds; a settings object only moves the list
    ledger: Path,
    host: str,
    port: int,
    *,
    web: Path = WEB_DIR,
    redact: Any = None,
    restart: str = "",
) -> LookupFreeServer:

    kit = LoadedKit(restart or relaunch(str(_HERE / "server.py"), str(ledger)))
    root = Path(tempfile.gettempdir()) / f"basicly-board-{os.getpid()}-{port}"
    vault_cli = tracker_cli().vault_cli

    def ask(path: str, query: str) -> tuple:
        return answer(routes.read_argv(ledger, path, parse_qs(query)), redact, read=True)

    views = refresh.Refresher(
        lambda: refresh.view_stamp(vault_cli, ledger),
        refresh.builder(vault_cli, ledger, ask, API),
        root,
        fetch=refresh.fetcher(vault_cli, ledger),
    )
    bound = {"ledger": ledger, "web": web, "bound": host, "kit": kit, "views": views}
    handler = type("BoundHandler", (Handler,), {**bound, "redact": staticmethod(redact)})
    served = LookupFreeServer((host, port), handler)
    served.kit = kit
    served.views = views
    return served


def address_in_use(error: OSError) -> bool:
    return error.errno in ADDRESS_IN_USE


def busy_port_refusal(host: str, port: int, relaunch: str) -> str:

    other = port + 1 if port < MAX_PORT else DEFAULT_PORT
    return (
        f"board: port {port} is in use on {host}, so nothing was served; start it on another "
        f"port with `{relaunch} --port {other}`, or with `--port 0` to let the system choose "
        "a free one"
    )


def relaunch(program: str, directory: str) -> str:

    starts = f"python3 {program}" if program.endswith(".py") else Path(program).name
    return f"{starts} serve {directory}"


def parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(
        description="Serve the tracker board page and its HTTP API on localhost."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    served = sub.add_parser("serve", help="serve the page and the API until Ctrl+C")
    served.add_argument("directory", help="the ledger directory")
    served.add_argument("--host", default=DEFAULT_HOST, help="the address to bind")
    served.add_argument("--port", type=int, default=DEFAULT_PORT, help="the port to bind")
    served.add_argument("--web", default="", help="serve your own page directory instead")
    return parser


def serve_as_a_person(environ: Any = os.environ) -> None:

    writers = tracker_cli().commands.writers
    for marker in (*writers.AGENT_MARKERS, writers.CLAUDE_CODE_MARKER):
        environ.pop(marker, None)


def run(args: Any, redact: Callable[[str], str] | None = None) -> int:

    serve_as_a_person()
    ledger = tracker_cli().commands.resolve_ledger(args.directory)
    web = Path(args.web) if args.web else WEB_DIR
    hosted = args.relaunch + ("" if args.host == DEFAULT_HOST else f" --host {args.host}")
    restart = hosted + ("" if args.port == DEFAULT_PORT else f" --port {args.port}")
    try:
        server = make_server(ledger, args.host, args.port, web=web, redact=redact, restart=restart)
    except OSError as error:
        if not address_in_use(error):
            raise
        sys.stderr.write(busy_port_refusal(args.host, args.port, hosted) + "\n")
        return EXIT_PORT_IN_USE
    host, port = server.server_address[:2]
    if args.host not in LOOPBACK:
        sys.stderr.write(f"board: {args.host} is not loopback; the network can write\n")
    sys.stderr.write(f"board: http://{host}:{port}/ serves {ledger}; API at {API}\n")
    watcher = reload.Watcher(server, server.kit).start()
    sys.setswitchinterval(SWITCH_INTERVAL_S)
    refresher = server.views
    refresher.tick()
    refresher.start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        sys.stderr.write("board: stopped\n")
    finally:
        refresher.stop()
        watcher.stop()
        server.server_close()
    if watcher.due:
        reload.restart()
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = parser().parse_args(argv)
    args.relaunch = relaunch(sys.argv[0], args.directory)
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
