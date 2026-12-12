"""Loopback-only workbench. The live buffer is local to one server instance."""

import json
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from .core import analyze, read_jsonl
from .diagnostics import diagnose
from .live import TraceStore
from .report import asset, render_html


class Workbench(ThreadingHTTPServer):
    def __init__(self, address):
        self.store = TraceStore()
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, body, mime="text/plain"):
        data = body.encode("utf8")
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        port = self.server.server_port
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        host = self.headers.get("Host")
        return host in hosts and self.headers.get("Origin", f"http://{host}") == f"http://{host}"

    def do_GET(self):
        if not self.allowed():
            return self.reply(403, "Invalid host")
        if self.path == "/api/v1/health":
            from . import __version__

            return self.reply(
                200, json.dumps({"service": "raglens", "version": __version__}), "application/json"
            )
        if self.path == "/":
            return self.reply(
                200,
                render_html(diagnose(read_jsonl(asset("unlabeled.jsonl")), k=3), interactive=True),
                "text/html",
            )
        if self.path == "/labeled":
            from .cli import demo

            return self.reply(200, render_html(demo(), interactive=True), "text/html")
        if self.path in ("/demo.jsonl", "/baseline.jsonl", "/unlabeled.jsonl"):
            return self.reply(200, asset(self.path[1:]), "application/x-ndjson")
        if self.path.split("?")[0] == "/api/v1/traces":
            args = parse_qs(urlsplit(self.path).query)
            snap = self.server.store.snapshot(args.get("after", [None])[0])
            if snap["rows"]:
                snap["report"] = diagnose(snap["rows"], k=3)
            return self.reply(200, json.dumps(snap, ensure_ascii=False), "application/json")
        return self.reply(404, "Not found")

    def do_POST(self):
        if (
            self.path
            not in ("/analyze", "/export", "/api/v1/traces", "/api/v1/diagnose", "/api/v1/export")
            or not self.allowed()
            or self.headers.get_content_type() != "application/json"
        ):
            return self.reply(403, "Invalid request")
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 8 * 1024 * 1024:
                return self.reply(413, "请求需小于 8 MiB，可用命令行处理更大的文件。")
            data = json.loads(self.rfile.read(size))
            if self.path == "/api/v1/traces":
                return self.reply(
                    201, json.dumps(self.server.store.append(data)), "application/json"
                )
            if self.path in ("/api/v1/diagnose", "/api/v1/export"):
                if not isinstance(data, dict):
                    raise ValueError("expected {rows:[...]} or {jsonl:string}")
                rows = data.get("rows")
                if isinstance(data.get("jsonl"), str):
                    rows = read_jsonl(data["jsonl"])
                if not isinstance(rows, list):
                    raise ValueError("expected an array of traces")
                result = diagnose(rows, k=data.get("k", 5))
                if self.path == "/api/v1/export":
                    return self.reply(200, render_html(result), "text/html")
                return self.reply(200, json.dumps(result), "application/json")
            if (
                not isinstance(data, dict)
                or not isinstance(data.get("current"), str)
                or not isinstance(data.get("baseline", ""), str)
            ):
                raise ValueError("Expected JSONL strings")
            data["current"].encode("utf8")
            base = data.get("baseline")
            result = analyze(
                read_jsonl(data["current"]),
                k=data.get("k", 5),
                baseline=read_jsonl(base) if base is not None else None,
            )
            if self.path == "/export":
                return self.reply(200, render_html(result), "text/html")
            return self.reply(200, json.dumps(result), "application/json")
        except (ValueError, RecursionError) as exc:
            if self.path.startswith("/api/"):
                return self.reply(400, json.dumps({"error": str(exc)}), "application/json")
            return self.reply(400, str(exc).encode("utf8", "replace").decode())


def serve_local(port, open_browser):
    with Workbench(("127.0.0.1", port)) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"RAGLens   {url}   Ctrl+C to stop", flush=True)
        if open_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
