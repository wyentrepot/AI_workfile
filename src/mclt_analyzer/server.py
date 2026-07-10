from __future__ import annotations

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import re
import tempfile
from typing import Optional
from urllib.parse import parse_qs, urlparse
import webbrowser

from .api import AnalysisStore


WEB_ROOT = Path(__file__).with_name("web")


class DashboardHandler(BaseHTTPRequestHandler):
    store: AnalysisStore

    def log_message(self, fmt: str, *args) -> None:
        print(f"[web] {self.address_string()} {fmt % args}")

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/"):
            self._api_get(parsed.path, parse_qs(parsed.query))
            return
        name = "index.html" if parsed.path in ("", "/") else parsed.path.lstrip("/")
        path = (WEB_ROOT / name).resolve()
        if WEB_ROOT.resolve() not in path.parents and path != WEB_ROOT.resolve():
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        if not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        content = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_POST(self) -> None:
        if self.path != "/api/analyze":
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        try:
            content_type = self.headers.get("Content-Type", "")
            boundary_match = re.search(r"boundary=(?:\"([^\"]+)\"|([^;]+))", content_type)
            if not boundary_match:
                raise ValueError("请求不是有效的文件上传")
            boundary = (boundary_match.group(1) or boundary_match.group(2)).encode()
            length = int(self.headers.get("Content-Length", "0"))
            if length > 500 * 1024 * 1024:
                raise ValueError("日志文件超过500MB限制")
            body = self.rfile.read(length)
            marker = b"--" + boundary
            file_data: Optional[bytes] = None
            filename = "uploaded.log"
            for part in body.split(marker):
                if b'name="file"' not in part:
                    continue
                header, sep, data = part.partition(b"\r\n\r\n")
                if not sep:
                    continue
                match = re.search(br'filename="([^"]*)"', header)
                if match:
                    filename = match.group(1).decode("utf-8", "replace") or filename
                file_data = data[:-2] if data.endswith(b"\r\n") else data
                break
            if file_data is None:
                raise ValueError("没有找到上传文件")
            upload_dir = Path(tempfile.gettempdir()) / "mclt-log-analyzer"
            upload_dir.mkdir(parents=True, exist_ok=True)
            safe_name = re.sub(r"[^\w.()\-\[\] ]", "_", Path(filename).name)
            target = upload_dir / safe_name
            target.write_bytes(file_data)
            summary = self.store.analyze(target)
            self._json({"ok": True, "summary": summary})
        except Exception as exc:
            self._json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)

    def _api_get(self, path: str, query) -> None:
        if path == "/api/overview":
            self._json(self.store.overview())
        elif path == "/api/meters":
            task = query.get("task", [None])[0]
            self._json(self.store.meters(int(task) if task not in (None, "") else None, query.get("q", [""])[0], query.get("state", [""])[0]))
        elif path == "/api/events":
            task = query.get("task", [None])[0]
            limit = min(int(query.get("limit", ["1000"])[0]), 5000)
            self._json(self.store.events(int(task) if task not in (None, "") else None, query.get("meter", [""])[0], limit))
        elif path == "/api/configuration":
            task = query.get("task", [None])[0]
            self._json(self.store.configuration(int(task) if task not in (None, "") else None))
        elif path == "/api/periods":
            task = query.get("task", [None])[0]
            self._json(self.store.periods(int(task) if task not in (None, "") else None))
        elif path == "/api/period":
            task = int(query.get("task", ["0"])[0])
            self._json(self.store.period(task, query.get("freeze", [""])[0]))
        elif path == "/api/issues":
            self._json(self.store.issues())
        else:
            self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)

    def _json(self, value, status=HTTPStatus.OK) -> None:
        content = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)


def serve(host: str = "127.0.0.1", port: int = 8765, initial_file: Optional[Path] = None, open_browser: bool = True) -> None:
    store = AnalysisStore()
    if initial_file:
        print(f"正在解析：{initial_file}")
        summary = store.analyze(initial_file)
        print(f"解析完成：{summary['event_count']}个事件，{summary['meter_count']}块表")
    handler = type("ConfiguredDashboardHandler", (DashboardHandler,), {"store": store})
    server = ThreadingHTTPServer((host, port), handler)
    url = f"http://{host}:{port}/"
    print(f"分钟采集日志分析器已启动：{url}")
    print("按 Ctrl+C 停止")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
