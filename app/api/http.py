"""HTTP routing and static file delivery for the local preview."""

import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from app.schemas.search import SearchRequest
from app.services.search import SearchService

STATIC_DIR = Path(__file__).resolve().parents[1] / "static"
ASSETS = {
    "/": ("index.html", "text/html"),
    "/static/style.css": ("style.css", "text/css"),
    "/static/search.js": ("search.js", "text/javascript"),
}


class DemoServer(ThreadingHTTPServer):
    def __init__(self, port: int, service: SearchService) -> None:
        self.service = service
        super().__init__(("127.0.0.1", port), DemoHandler)


class DemoHandler(BaseHTTPRequestHandler):
    server: DemoServer

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/api/data":
            self._json(self.server.service.stats)
        elif path in ASSETS:
            file, mime = ASSETS[path]
            self._respond((STATIC_DIR / file).read_bytes(), f"{mime}; charset=utf-8")
        else:
            self.send_error(404)

    def do_POST(self) -> None:
        if urlsplit(self.path).path != "/api/search":
            self.send_error(404)
            return
        if self.headers.get_content_type() != "application/json":
            self._json({"issues": ["JSON 검색 요청만 지원합니다."]}, 415)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 4096:
                raise ValueError
            request = SearchRequest.from_payload(json.loads(self.rfile.read(size)))
        except ValueError:
            self._json({"issues": ["검색어를 1~200자로 입력해 주세요."]}, 400)
            return
        try:
            self._json(self.server.service.search(request))
        except Exception:
            logging.exception("Search failed")
            self._json({"issues": ["검색 중 오류가 발생했습니다. 다른 질문으로 다시 시도해 주세요."]}, 500)

    def _json(self, payload: dict, status: int = 200) -> None:
        self._respond(json.dumps(payload, ensure_ascii=False).encode(), "application/json; charset=utf-8", status)

    def _respond(self, data: bytes, mime: str, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
