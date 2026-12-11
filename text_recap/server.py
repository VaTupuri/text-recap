"""A tiny local web server for the UI. Listens on 127.0.0.1 only and requires a per-run token."""
from __future__ import annotations

import json
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import analyze, slides

WEB = Path(__file__).parent / "web"
SETTINGS_URLS = {
    "fda": "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles",
    "contacts": "x-apple.systempreferences:com.apple.preference.security?Privacy_Contacts",
    "icloud": "x-apple.systempreferences:com.apple.systempreferences.AppleIDSettings",
}
# Running as a packaged "Text Recap.app" (PyInstaller sets sys.frozen) rather than from a terminal.
APP_MODE = getattr(sys, "frozen", False)


def app_bundle() -> Path | None:
    exe = Path(sys.executable).resolve()  # .../Text Recap.app/Contents/MacOS/Text Recap
    bundle = exe.parents[2] if len(exe.parents) > 2 else None
    return bundle if bundle and bundle.suffix == ".app" else None


def make_handler(token: str, port_ref: list, state: dict):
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
                return self._json({**analyze.check_access(), "app": APP_MODE})
            if url.path == "/api/coverage":
                try:
                    return self._json(analyze.coverage(int(q.get("year", ["0"])[0])))
                except ValueError:
                    return self._json({"error": "bad year"}, 400)
                except Exception as e:  # noqa: BLE001 - access errors surface as the setup screen
                    return self._json({"error": str(e)}, 403)
            if url.path == "/api/ping":
                state["last_ping"] = time.monotonic()
                return self._json({"ok": True})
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
            if url.path == "/api/open-messages":
                subprocess.run(["open", "-a", "Messages"], check=False)
                return self._json({"ok": True})
            if url.path == "/api/quit":
                self._json({"ok": True})
                return state["stop"]()
            if url.path == "/api/relaunch":
                # macOS only applies a new Full Disk Access grant to a fresh process.
                bundle = app_bundle()
                if not bundle:
                    return self._json({"ok": False})
                self._json({"ok": True})
                subprocess.Popen(["/bin/sh", "-c", f'sleep 1; open -n "$0"', str(bundle)])
                return state["stop"]()
            return self._send(404, b"not found", "text/plain")

    return Handler


def serve(open_browser: bool = True, port: int = 0) -> None:
    token = secrets.token_urlsafe(16)
    port_ref = [0]
    state: dict = {"last_ping": None}
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(token, port_ref, state))
    state["stop"] = lambda: threading.Thread(target=httpd.shutdown, daemon=True).start()
    port_ref[0] = httpd.server_address[1]
    url = f"http://127.0.0.1:{port_ref[0]}/?t={token}"
    print(f"Text Recap is running at {url}\nEverything stays on this Mac. Press Ctrl+C to quit.", flush=True)
    if open_browser:
        threading.Timer(0.3, webbrowser.open, args=(url,)).start()
    if APP_MODE:
        # A packaged app has no terminal to Ctrl+C: quit once the browser tab has been closed for a while.
        def watchdog():
            while True:
                time.sleep(10)
                last = state["last_ping"]
                if last is not None and time.monotonic() - last > 45:
                    return state["stop"]()
        threading.Thread(target=watchdog, daemon=True).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nBye!")
    finally:
        httpd.server_close()
