"""A tiny local web server for the UI. Listens on 127.0.0.1 only and requires a per-run token."""
from __future__ import annotations

import json
import secrets
import subprocess
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import analyze, slides

WEB = Path(__file__).parent / "web"
SETTINGS_URLS = {
    "fda": "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles",
    "contacts": "x-apple.systempreferences:com.apple.preference.security?Privacy_Contacts",
}


def make_handler(token: str, port_ref: list):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep the terminal quiet
            pass

        def _send(self, code: int, body: bytes, ctype: str):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code: int = 200):
            self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json")

        def _allowed(self, q) -> bool:
            # Block DNS-rebinding and other local pages: only our own host and our own token.
            host_ok = self.headers.get("Host") in (f"127.0.0.1:{port_ref[0]}", f"localhost:{port_ref[0]}")
            return host_ok and secrets.compare_digest(q.get("t", [""])[0], token)

        def do_GET(self):
            url = urlparse(self.path)
            q = parse_qs(url.query)
            if not self._allowed(q):
                return self._send(403, b"forbidden", "text/plain")
            if url.path == "/":
                return self._send(200, (WEB / "index.html").read_bytes(), "text/html; charset=utf-8")
            if url.path == "/api/status":
                return self._json(analyze.check_access())
            if url.path == "/api/recap":
                try:
                    year = int(q.get("year", ["0"])[0])
                    stats = analyze.analyze(year)
                except analyze.AccessError as e:
                    return self._json({"error": "access", "detail": str(e)}, 403)
                except ValueError:
                    return self._json({"error": "bad year"}, 400)
                return self._json({"slides": slides.build(stats)})
            return self._send(404, b"not found", "text/plain")

        def do_POST(self):
            url = urlparse(self.path)
            q = parse_qs(url.query)
            if not self._allowed(q):
                return self._send(403, b"forbidden", "text/plain")
            if url.path == "/api/open-settings" and q.get("pane", [""])[0] in SETTINGS_URLS:
                subprocess.run(["open", SETTINGS_URLS[q["pane"][0]]], check=False)
                return self._json({"ok": True})
            return self._send(404, b"not found", "text/plain")

    return Handler


def serve(open_browser: bool = True, port: int = 0) -> None:
    token = secrets.token_urlsafe(16)
    port_ref = [0]
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(token, port_ref))
    port_ref[0] = httpd.server_address[1]
    url = f"http://127.0.0.1:{port_ref[0]}/?t={token}"
    print(f"Text Recap is running at {url}\nEverything stays on this Mac. Press Ctrl+C to quit.", flush=True)
    if open_browser:
        threading.Timer(0.3, webbrowser.open, args=(url,)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nBye!")
    finally:
        httpd.server_close()
