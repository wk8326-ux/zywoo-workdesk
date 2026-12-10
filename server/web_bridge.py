"""Lightweight local-only HTTP bridge serving dist/app.html in a full-screen browser.

Binds strictly to 127.0.0.1 and dispatches /api/tool POST requests directly to the
in-process MCP tool registry so the standalone browser and AGY share the exact same
local SQLite data directory in real time.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import socket
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlencode, urlparse


def serialize_tool_result(res: Any) -> dict[str, Any]:
    """Convert an MCP CallToolResult (or plain dict) into JSON-serializable tool payload."""
    if isinstance(res, dict):
        return {
            "isError": bool(res.get("isError", False)),
            "content": res.get("content") or [],
            "structuredContent": res.get("structuredContent"),
        }
    is_err = bool(getattr(res, "isError", False))
    raw_content = getattr(res, "content", None) or []
    content_out: list[dict[str, Any]] = []
    for item in raw_content:
        if isinstance(item, dict):
            content_out.append(item)
        else:
            content_out.append({
                "type": str(getattr(item, "type", "text") or "text"),
                "text": str(getattr(item, "text", "") or ""),
            })
    structured = getattr(res, "structuredContent", None)
    return {
        "isError": is_err,
        "content": content_out,
        "structuredContent": structured,
    }


def invoke_registered_tool(
    tool_registry: dict[str, Callable[..., Any]],
    name: str,
    arguments: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Invoke a registered tool function safely by name and return serialized CallToolResult."""
    fn = tool_registry.get(name)
    if fn is None:
        return {
            "isError": True,
            "content": [{"type": "text", "text": f"未知工具：{name}"}],
            "structuredContent": None,
        }
    args = arguments if isinstance(arguments, dict) else {}
    try:
        sig = inspect.signature(fn)
        has_varkw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
        call_kwargs = dict(args) if has_varkw else {k: v for k, v in args.items() if k in sig.parameters}
        res = fn(**call_kwargs)
        if inspect.isawaitable(res):
            res = asyncio.run(res)
        return serialize_tool_result(res)
    except Exception as exc:
        return {
            "isError": True,
            "content": [{"type": "text", "text": str(exc)}],
            "structuredContent": None,
        }


DEFAULT_WEB_PORT = 28765


class _ExclusiveThreadingHTTPServer(ThreadingHTTPServer):
    """Prevent Windows SO_REUSEADDR silent port-collision with already-bound processes."""

    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self) -> None:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            try:
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            except OSError:
                pass
        super().server_bind()


class LocalWebBridge:
    """Thread-safe loopback-only HTTP server for full-screen browser access."""

    def __init__(
        self,
        html_path: Path,
        tool_registry: dict[str, Callable[..., Any]],
        *,
        data_dir: Path | None = None,
        preferred_port: int = DEFAULT_WEB_PORT,
    ) -> None:
        self.html_path = Path(html_path)
        self.tool_registry = tool_registry
        self.data_dir = Path(data_dir) if data_dir else None
        self.preferred_port = int(preferred_port)
        self._lock = threading.Lock()
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._port: int = 0

    @property
    def port(self) -> int:
        return self._port

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self._port}" if self._port else ""

    def build_url(self, *, project_id: str = "", subtab: str = "") -> str:
        if not self._port:
            self.start()
        params: dict[str, str] = {}
        if project_id:
            params["project"] = project_id
        if subtab:
            params["tab"] = subtab
        qs = f"?{urlencode(params)}" if params else ""
        return f"http://127.0.0.1:{self._port}/{qs}"

    def start(self) -> str:
        with self._lock:
            if self._httpd is not None and self._port > 0:
                return self.base_url

            bridge = self

            class _Handler(BaseHTTPRequestHandler):
                protocol_version = "HTTP/1.1"

                def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                    # Keep MCP stdio clean; never print HTTP access logs to stderr/stdout
                    return

                def _send_bytes(self, body: bytes, content_type: str, status: int = 200) -> None:
                    self.send_response(status)
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(body)

                def _send_json(self, payload: dict[str, Any], status: int = 200) -> None:
                    raw = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
                    self._send_bytes(raw, "application/json; charset=utf-8", status=status)

                def do_GET(self) -> None:
                    parsed = urlparse(self.path)
                    if parsed.path == "/api/health":
                        self._send_json({
                            "ok": True,
                            "mode": "standalone_web",
                            "port": bridge.port,
                            "data_dir": str(bridge.data_dir or ""),
                            "tools": len(bridge.tool_registry),
                        })
                        return

                    if parsed.path in ("/", "/index.html", "/app.html"):
                        if not bridge.html_path.exists():
                            self._send_bytes(
                                "工作台前端未构建，请先在 ui 目录执行 node build.mjs".encode("utf-8"),
                                "text/plain; charset=utf-8",
                                status=HTTPStatus.NOT_FOUND,
                            )
                            return
                        html = bridge.html_path.read_text(encoding="utf-8")
                        inject = "<script>window.__ZYWOO_STANDALONE_WEB__=true;</script>"
                        if "</head>" in html:
                            html = html.replace("</head>", f"{inject}\n</head>", 1)
                        else:
                            html = inject + html
                        self._send_bytes(html.encode("utf-8"), "text/html; charset=utf-8", status=200)
                        return

                    self._send_json({"error": "not_found"}, status=HTTPStatus.NOT_FOUND)

                def do_POST(self) -> None:
                    parsed = urlparse(self.path)
                    if parsed.path != "/api/tool":
                        self._send_json({"error": "not_found"}, status=HTTPStatus.NOT_FOUND)
                        return
                    try:
                        length = int(self.headers.get("Content-Length", "0") or "0")
                    except Exception:
                        length = 0
                    raw = self.rfile.read(max(0, length)) if length > 0 else b"{}"
                    try:
                        req = json.loads(raw.decode("utf-8"))
                    except Exception:
                        self._send_json(
                            {"isError": True, "content": [{"type": "text", "text": "请求 JSON 格式无效"}], "structuredContent": None},
                            status=HTTPStatus.BAD_REQUEST,
                        )
                        return
                    name = str(req.get("name") or "").strip()
                    arguments = req.get("arguments") if isinstance(req.get("arguments"), dict) else {}
                    result = invoke_registered_tool(bridge.tool_registry, name, arguments)
                    self._send_json(result, status=200)

            httpd: ThreadingHTTPServer | None = None
            candidates: list[int] = []
            if self.preferred_port > 0:
                candidates.extend(range(self.preferred_port, min(self.preferred_port + 11, 65535)))
            candidates.append(0)
            for cand_port in candidates:
                try:
                    httpd = _ExclusiveThreadingHTTPServer(("127.0.0.1", cand_port), _Handler)
                    break
                except OSError:
                    if cand_port == 0:
                        raise
            assert httpd is not None
            self._httpd = httpd
            self._port = int(httpd.server_address[1])
            self._thread = threading.Thread(
                target=httpd.serve_forever,
                kwargs={"poll_interval": 0.25},
                name="zywoo-local-web-bridge",
                daemon=True,
            )
            self._thread.start()
            return self.base_url

    def open_in_browser(self, *, project_id: str = "", subtab: str = "") -> str:
        url = self.build_url(project_id=project_id, subtab=subtab)
        try:
            webbrowser.open(url)
        except Exception:
            pass
        return url

    def stop(self) -> None:
        with self._lock:
            if self._httpd is not None:
                try:
                    self._httpd.shutdown()
                    self._httpd.server_close()
                except Exception:
                    pass
                self._httpd = None
                self._port = 0
                self._thread = None
