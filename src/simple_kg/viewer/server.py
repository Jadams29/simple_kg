# src/simple_kg/viewer/server.py
"""The local, read-only viewer server behind simple-kg serve (docs/specs/viewer.md §3).

Built on Python's standard http.server. Each request opens the database read-only, so the
page always shows the current data and no request can change it.
"""

import json
import logging
import re
import sys
from collections.abc import Callable
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast
from urllib.parse import parse_qs, urlsplit

from simple_kg.matching import normalise_id
from simple_kg.store import Store
from simple_kg.viewer import (
    DEFAULT_MAX_NODES,
    Direction,
    Mode,
    asset,
    export_page,
    filter_view,
    graph_meta,
    select_graph,
)

_log = logging.getLogger(__name__)

DEFAULT_PORT = 8765
MAX_HOPS = 10
MAX_PAGE = 500
MAX_BODY = 8 * 1024 * 1024
_FORM = "application/x-www-form-urlencoded"
_LOCAL_HOSTS = {"127.0.0.1", "localhost"}
_ASSETS: dict[str, str] = {
    "graph.css": "text/css; charset=utf-8",
    "viewer.css": "text/css; charset=utf-8",
    "graph.js": "text/javascript; charset=utf-8",
    "viewer.js": "text/javascript; charset=utf-8",
    "force-graph.min.js": "text/javascript; charset=utf-8",
    "3d-force-graph.min.js": "text/javascript; charset=utf-8",
}
_PAGE_CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; connect-src 'self'; base-uri 'none'; form-action 'self'; "
    "frame-ancestors 'none'"
)
_NOT_ALLOWED = HTTPStatus.METHOD_NOT_ALLOWED


class BadRequest(ValueError):
    """A request parameter is missing or invalid (answered with 400)."""


class NotFound(LookupError):
    """The requested thing does not exist (answered with 404)."""


class _Refused(Exception):
    """A POST the server will not read; carries the status to answer with."""

    def __init__(self, status: HTTPStatus, message: str) -> None:
        super().__init__(message)
        self.status = status


def _one(params: dict[str, list[str]], name: str, default: str | None = None) -> str | None:
    values = params.get(name)
    return values[-1] if values else default


def _int(params: dict[str, list[str]], name: str, default: int, low: int, high: int) -> int:
    raw = _one(params, name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise BadRequest(f"{name} must be a whole number") from None
    if not low <= value <= high:
        raise BadRequest(f"{name} must be between {low} and {high}")
    return value


def _choice(params: dict[str, list[str]], name: str, choices: tuple[str, ...], default: str) -> str:
    value = _one(params, name, default) or default
    if value not in choices:
        raise BadRequest(f"{name} must be one of {', '.join(choices)}")
    return value


def _bound(params: dict[str, list[str]], name: str) -> int | None:
    """Read an optional reference-count bound; absent or empty means no bound."""
    if not _one(params, name):
        return None
    return _int(params, name, 0, 0, 10**9)


def _list_filters(params: dict[str, list[str]]) -> dict[str, Any]:
    """Read the document list filters shared by the list endpoints.

    They are q, status, label and the reference-count bounds min_out, max_out, min_in, max_in.
    """
    status = _one(params, "status") or None
    if status not in (None, "ingested", "referenced"):
        raise BadRequest("status must be ingested or referenced")
    return {
        "query": _one(params, "q") or None,
        "status": status,
        "label": _one(params, "label") or None,
        **{name: _bound(params, name) for name in ("min_out", "max_out", "min_in", "max_in")},
    }


def _filename(mode: str, starts: list[str]) -> str:
    name = starts[0] + (f"-and-{len(starts) - 1}-more" if len(starts) > 1 else "")
    return f"simple-kg-{mode}-{re.sub(r'[^A-Za-z0-9._-]', '_', name)}.html"


class _Handler(BaseHTTPRequestHandler):
    """Answers GET requests from the viewer page, and POST for the graph and export.

    POST carries the same form parameters as GET in its body, so a selection of thousands of
    documents does not run into the URL length limit. Neither method changes the database.
    """

    server_version = "simple-kg"
    protocol_version = "HTTP/1.1"

    @property
    def db_path(self) -> Path:
        return cast("_Server", self.server).db_path

    # -- plumbing -------------------------------------------------------------------------

    def log_message(self, format: str, *args: Any) -> None:
        _log.debug("%s - %s", self.address_string(), format % args)

    def _send(
        self,
        status: HTTPStatus,
        body: bytes,
        content_type: str,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, data: object, status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(data, ensure_ascii=False).encode()
        self._send(status, body, "application/json; charset=utf-8")

    def _error(self, status: HTTPStatus, message: str) -> None:
        self._json({"error": message}, status)

    def _host_ok(self) -> bool:
        """Only answer requests addressed to this computer (blocks DNS rebinding)."""
        host = (self.headers.get("Host") or "").strip().lower()
        name = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
        return name in _LOCAL_HOSTS

    # -- methods --------------------------------------------------------------------------

    def _routes(self) -> dict[str, Callable[[dict[str, list[str]]], None]]:
        return {
            "/": self._page,
            "/api/info": self._info,
            "/api/documents": self._documents,
            "/api/document-ids": self._document_ids,
            "/api/graph": self._graph,
            "/api/export": self._export,
        }

    def do_GET(self) -> None:
        """Route a GET request."""
        if not self._host_ok():
            self._error(HTTPStatus.FORBIDDEN, "this server only answers requests to localhost")
            return
        url = urlsplit(self.path)
        self._dispatch(url.path, parse_qs(url.query))

    def do_POST(self) -> None:
        """Route a POST to the graph or export, reading its form body as extra parameters."""
        if not self._host_ok():
            self._error(HTTPStatus.FORBIDDEN, "this server only answers requests to localhost")
            return
        url = urlsplit(self.path)
        if url.path not in ("/api/graph", "/api/export"):
            self._refuse()
            return
        try:
            body = self._form_body()
        except _Refused as exc:
            self.close_connection = True
            self._error(exc.status, str(exc))
            return
        params = parse_qs(url.query)
        for name, values in parse_qs(body).items():
            params.setdefault(name, []).extend(values)
        self._dispatch(url.path, params)

    def _form_body(self) -> str:
        """Read a POST body, which must be a form of at most MAX_BODY bytes."""
        content_type = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if content_type != _FORM:
            raise _Refused(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, f"send the parameters as {_FORM}")
        try:
            length = int(self.headers.get("Content-Length") or "")
        except ValueError:
            raise _Refused(HTTPStatus.LENGTH_REQUIRED, "Content-Length is required") from None
        if not 0 <= length <= MAX_BODY:
            raise _Refused(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "the request is too large")
        return self.rfile.read(length).decode("utf-8", errors="replace")

    def _dispatch(self, path: str, params: dict[str, list[str]]) -> None:
        routes = self._routes()
        try:
            if path.startswith("/assets/"):
                self._asset(path.removeprefix("/assets/"))
            elif path in routes:
                routes[path](params)
            else:
                raise NotFound(f"no page at {path}")
        except BadRequest as exc:
            self._error(HTTPStatus.BAD_REQUEST, str(exc))
        except NotFound as exc:
            self._error(HTTPStatus.NOT_FOUND, str(exc))
        except Exception:
            _log.exception("viewer request failed: %s", self.path)
            self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "the server hit an error; see its log")

    def do_HEAD(self) -> None:
        """Answer HEAD like GET without the body."""
        self.do_GET()

    def _refuse(self) -> None:
        self._error(_NOT_ALLOWED, "the viewer is read-only")

    do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _refuse

    # -- routes ---------------------------------------------------------------------------

    def _page(self, params: dict[str, list[str]]) -> None:
        body = asset("viewer.html").encode()
        headers = {"Content-Security-Policy": _PAGE_CSP, "X-Frame-Options": "DENY"}
        self._send(HTTPStatus.OK, body, "text/html; charset=utf-8", headers)

    def _asset(self, name: str) -> None:
        if name not in _ASSETS:
            raise NotFound(f"no file {name}")
        self._send(HTTPStatus.OK, asset(name).encode(), _ASSETS[name])

    def _info(self, params: dict[str, list[str]]) -> None:
        with Store(self.db_path, read_only=True) as store:
            stats = store.stats()
            max_out, max_in = store.reference_count_max()
        self._json(
            {
                "database": self.db_path.name,
                "documents": stats["documents"],
                "labels": sorted(stats["labels"]),
                "max_out": max_out,
                "max_in": max_in,
            }
        )

    def _documents(self, params: dict[str, list[str]]) -> None:
        with Store(self.db_path, read_only=True) as store:
            total, items = store.document_page(
                **_list_filters(params),
                offset=_int(params, "offset", 0, 0, 10**9),
                limit=_int(params, "limit", 100, 1, MAX_PAGE),
            )
        self._json({"total": total, "items": items})

    def _document_ids(self, params: dict[str, list[str]]) -> None:
        with Store(self.db_path, read_only=True) as store:
            ids = store.document_ids(**_list_filters(params))
        self._json({"ids": ids})

    def _select(self, params: dict[str, list[str]], store: Store) -> Any:
        raw = [s for s in params.get("start", []) if s.strip()]
        starts = list(dict.fromkeys(normalise_id(s) for s in raw))
        if not starts:
            raise BadRequest("tick at least one document")
        for doc in starts:
            if store.document(doc) is None:
                raise NotFound(f"unknown document {doc}")
        direction = cast("Direction", _choice(params, "direction", ("both", "out", "in"), "both"))
        labels = params.get("label")
        view = select_graph(
            store,
            starts,
            hops=_int(params, "hops", 1, 0, MAX_HOPS),
            direction=direction,
            labels=labels,
            max_nodes=DEFAULT_MAX_NODES,
        )
        return starts, view

    def _graph(self, params: dict[str, list[str]]) -> None:
        with Store(self.db_path, read_only=True) as store:
            _, view = self._select(params, store)
        self._json(
            {
                "nodes": view.nodes,
                "links": view.links,
                "left_out": view.left_out,
                "meta": graph_meta(self.db_path),
            }
        )

    def _export(self, params: dict[str, list[str]]) -> None:
        mode = cast("Mode", _choice(params, "mode", ("2d", "3d"), "2d"))
        with Store(self.db_path, read_only=True) as store:
            starts, view = self._select(params, store)
        view = filter_view(
            view,
            hide_status=set(params.get("hide_status", [])),
            hide_labels=set(params.get("hide_label", [])),
            hide_unconnected=_one(params, "hide_unconnected") == "1",
        )
        page = export_page(view, mode=mode, source=self.db_path).encode()
        disposition = f'attachment; filename="{_filename(mode, starts)}"'
        self._send(
            HTTPStatus.OK,
            page,
            "text/html; charset=utf-8",
            {"Content-Disposition": disposition},
        )


class _Server(ThreadingHTTPServer):
    """A threading HTTP server that knows which database to read."""

    daemon_threads = True
    # On Windows SO_REUSEADDR lets a second server take a port already in use.
    allow_reuse_address = sys.platform != "win32"

    def __init__(self, address: tuple[str, int], db_path: Path) -> None:
        self.db_path = db_path
        super().__init__(address, _Handler)


def make_server(db_path: str | Path, *, port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
    """Create the viewer server on 127.0.0.1 (not started).

    Args:
        db_path: The database to show; it is only ever opened read-only.
        port: TCP port; 0 picks a free one (see server.server_address).

    Returns:
        The bound server; call serve_forever() to run it and server_close() when done.

    Raises:
        OSError: If the port is in use.
    """
    return _Server(("127.0.0.1", port), Path(db_path))
