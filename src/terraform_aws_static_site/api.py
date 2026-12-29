"""HTTP API for the Terraform validator service.

Stdlib http.server only. JSON in, JSON out; typed errors from the service
layer map to status codes, everything else is a 500 with no stack trace
leaked to the client.
"""
from __future__ import annotations
import json, logging, re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
from .errors import ValidationError

logger = logging.getLogger(__name__.split(".")[0])

def _int_param(query: dict, name: str, default: int) -> int:
    raw = query.get(name, [None])[0]
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        raise ValidationError(f"{name} must be an integer")

def _str_param(query: dict, name: str, default=None):
    return query.get(name, [default])[0]


def build_routes(service):
    return [
        ("GET", r"/", lambda m, q, b, h: (200, {"service": "terraform-aws-static-site",
            "endpoints": ["GET /health", "GET /metrics", "POST /validate",
                          "POST /validate/text", "GET /inventory", "GET /history",
                          "GET /runs/{id}", "GET /runs/{id}/sarif",
                          "GET /compare?older=&newer="]})),
        ("GET", r"/health", lambda m, q, b, h: (200, service.health())),
        ("GET", r"/metrics", lambda m, q, b, h: (200, service.metrics())),
        ("POST", r"/validate", lambda m, q, b, h: (200, service.validate_directory(
            b.get("directory"), label=b.get("label")))),
        ("POST", r"/validate/text", lambda m, q, b, h: (200, service.validate_text(
            b.get("text", ""), label=b.get("label", "submitted-text")))),
        ("GET", r"/inventory", lambda m, q, b, h: (200, service.inventory(
            kind=_str_param(q, "kind"), query=_str_param(q, "q"),
            limit=_int_param(q, "limit", 20), offset=_int_param(q, "offset", 0)))),
        ("GET", r"/history", lambda m, q, b, h: (200, service.history(
            status=_str_param(q, "status"), query=_str_param(q, "q"),
            limit=_int_param(q, "limit", 20), offset=_int_param(q, "offset", 0)))),
        ("GET", r"/runs/(?P<id>\d+)/sarif", lambda m, q, b, h: (200, service.sarif(int(m.group("id"))))),
        ("GET", r"/runs/(?P<id>\d+)", lambda m, q, b, h: (200, service.get_run(int(m.group("id"))))),
        ("GET", r"/compare", lambda m, q, b, h: (200, service.compare(
            _int_param(q, "older", 0), _int_param(q, "newer", 0)))),
    ]


def make_handler(service):
    routes = build_routes(service)
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        def log_message(self, fmt, *args):
            pass
        def _send(self, status, body):
            payload = json.dumps(body, default=str).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        def _body(self):
            length = int(self.headers.get("Content-Length") or 0)
            if length > 2_000_000:
                raise ValidationError("request body too large (2 MB limit)")
            raw = self.rfile.read(length) if length else b""
            if not raw:
                return {}
            try:
                data = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                raise ValidationError("request body must be valid JSON")
            if not isinstance(data, dict):
                raise ValidationError("request body must be a JSON object")
            return data
        def _dispatch(self, method):
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)
            try:
                for route_method, pattern, func in routes:
                    match = re.fullmatch(pattern, parsed.path)
                    if route_method == method and match:
                        body = self._body() if method in ("POST", "PUT", "PATCH") else {}
                        status, result = func(match, query, body, self.headers)
                        self._send(status, result)
                        return
                self._send(404, {"error": {"code": "not_found",
                    "message": f"no route for {method} {parsed.path}"}})
            except Exception as exc:  # typed errors carry status/code
                status = getattr(exc, "status", 500)
                code = getattr(exc, "code", "internal_error")
                if status >= 500:
                    logger.exception("request failed")
                self._send(status, {"error": {"code": code, "message": str(exc)}})
        def do_GET(self): self._dispatch("GET")
        def do_POST(self): self._dispatch("POST")
        def do_DELETE(self): self._dispatch("DELETE")
    return Handler

def make_server(service, host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), make_handler(service))
    server.daemon_threads = True
    return server

def serve(service, host: str, port: int) -> None:
    server = make_server(service, host, port)
    print(f"listening on http://{host}:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown(); server.server_close()
