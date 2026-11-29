# -*- coding: utf-8 -*-
"""Lucent Trailers: a small web server inside Kodi (runs in the add-on's service).

- /m/<name>.mpd  serves a manifest the player made (from the add-on's folder)
- /v?u=<address> passes a YouTube stream on to the player, with the headers YouTube wants, and asks again when
  YouTube answers 403 / 429 / 5xx now and then (without this a trailer can stop after a minute).
The port is put in the Home window property PORT_PROPERTY, so the player can find it."""
import os
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn

import common
import youtube

PORT_PROPERTY = "lucent.trailers.port"
MPD_DIR = os.path.join(common.PROFILE, "mpd")
os.makedirs(MPD_DIR, exist_ok=True)
RETRY = (0.3, 0.6, 1.2, 2.4)
ALLOWED = ("googlevideo.com", "youtube.com", "ytimg.com")


def relay_url(port, url):
    return "http://127.0.0.1:%d/v?u=%s" % (port, urllib.parse.quote(url, safe=""))


def mpd_url(port, name):
    return "http://127.0.0.1:%d/m/%s" % (port, name)


def write_mpd(name, text):
    """Keep the manifest; old ones (over a day) are cleared on the way."""
    now = time.time()
    for old in os.listdir(MPD_DIR):
        try:
            if now - os.path.getmtime(os.path.join(MPD_DIR, old)) > 86400:
                os.remove(os.path.join(MPD_DIR, old))
        except OSError:
            pass
    path = os.path.join(MPD_DIR, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_HEAD(self):
        self.do_GET(head=True)

    def do_GET(self, head=False):
        path, _, query = self.path.partition("?")
        if path.startswith("/m/"):
            return self._mpd(os.path.basename(path), head)
        if path == "/v":
            url = urllib.parse.parse_qs(query).get("u", [""])[0]
            host = urllib.parse.urlparse(url).hostname or ""
            if url.startswith("https://") and host.endswith(ALLOWED):
                return self._relay(url, head)
        if path == "/ping":
            return self._send(200, b"ok", "text/plain", head)
        self._send(404, b"", "text/plain", head)

    def _send(self, code, body, kind, head=False):
        try:
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if not head:
                self.wfile.write(body)
        except OSError:
            pass

    def _mpd(self, name, head):
        try:
            with open(os.path.join(MPD_DIR, name), "rb") as handle:
                body = handle.read()
        except OSError:
            return self._send(404, b"", "text/plain", head)
        self._send(200, body, "application/dash+xml", head)

    def _relay(self, url, head):
        headers = dict(youtube.STREAM_HEADERS)
        headers["Accept-Encoding"] = "identity"
        if self.headers.get("Range"):
            headers["Range"] = self.headers["Range"]
        response = None
        for attempt in range(len(RETRY) + 1):
            request = urllib.request.Request(url, headers=headers, method="HEAD" if head else "GET")
            try:
                response = urllib.request.urlopen(request, timeout=30)
                break
            except urllib.error.HTTPError as error:
                retry = error.code in (403, 429) or error.code >= 500
                if retry and attempt < len(RETRY):
                    time.sleep(RETRY[attempt])
                    continue
                common.log("stream answered %s after %d tries" % (error.code, attempt + 1))
                return self._send(error.code, b"", "text/plain", head)
            except (urllib.error.URLError, OSError) as error:
                if attempt < len(RETRY):
                    time.sleep(RETRY[attempt])
                    continue
                common.log("stream not reachable: %s" % type(error).__name__)
                return self._send(502, b"", "text/plain", head)
        try:
            with response:
                self.send_response(response.status)
                for key in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges", "Last-Modified"):
                    if response.headers.get(key):
                        self.send_header(key, response.headers[key])
                if not response.headers.get("Accept-Ranges"):
                    self.send_header("Accept-Ranges", "bytes")
                self.end_headers()
                if head:
                    return
                while True:
                    chunk = response.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
        except OSError:
            pass                                        # the player closed the connection (seek, stop): fine


class Server(ThreadingMixIn, HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def start():
    """Start on a free port on 127.0.0.1 only. Returns (server, port)."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    server = Server(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, port
