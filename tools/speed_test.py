"""The weekly speed measurement (speedtest.py), against a small server on this computer. Run from the repo folder:
PYTHONPATH=tools/kodistub:plugin.video.lucent/resources/lib python3 tools/speed_test.py
Checks: a search never measures, the service does it later, it makes way for a video or a search, and no address or
login ends up in the log or in the note."""
import http.server
import json
import socket
import threading
import time

import speedtest
import scrapers
import streams
import usenet
import util

CACHE, STORE, LOGS, FAILS, ASKED, HOME = {}, {}, [], [], [], {}
util.cache_get = lambda key, ttl: json.loads(json.dumps(CACHE[key])) if key in CACHE else None
util.cache_set = lambda key, value: CACHE.__setitem__(key, value)
util.cache_drop = lambda key: CACHE.pop(key, None)
util.load_json = lambda name, default=None: dict(STORE.get(name, default or {}))
util.save_json = lambda name, value: STORE.__setitem__(name, value)
util.log = lambda message, *a: LOGS.append(message)
util.notify = lambda message, *a: None
VIDEO = {"on": False}
util.video_playing = lambda: VIDEO["on"]
util.HOME = type("H", (), {"setProperty": lambda s, k, v: HOME.__setitem__(k, v), "getProperty": lambda s, k: HOME.get(k, ""),
                           "clearProperty": lambda s, k: HOME.pop(k, None)})()
IDLE = {"s": 100}
speedtest.xbmc.getGlobalIdleTime = lambda: IDLE["s"]
usenet._en_login = lambda: ("someone", "PASSWORD")


def check(what, ok):
    print(("ok    " if ok else "FOUT  ") + what)
    if not ok:
        FAILS.append(what)


class Server(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        ASKED.append((self.path, dict(self.headers)))
        if "gone" in self.path:
            self.send_error(404)
            return
        self.send_response(206)
        self.end_headers()
        try:
            for _ in range(12 if "small" not in self.path else 1):
                self.wfile.write(b"x" * 1048576)
                time.sleep(0.05)
        except OSError:
            pass

    def log_message(self, *args):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = "http://127.0.0.1:%d" % server.server_port


def debrid(path):
    return [{"kind": "debrid", "cached": True, "url": BASE + path + "|X-Extra=1&Range=no"}]


def due():
    """Quiet twice in a row, as the service asks every 30 seconds."""
    return speedtest.due() or speedtest.due()


def older(seconds=61):
    for row in CACHE[speedtest.TODO].values():
        row["at"] -= seconds


# 1. the search only writes it down
started = time.time()
check("never measured: 0, at once, nothing downloaded", streams.debrid_speed(debrid("/SECRET")) == 0 and not ASKED and time.time() - started < 0.1)
check("Easynews too", usenet._en_speed("http://someone:PASSWORD@127.0.0.1:%d/dl" % server.server_port, "file", "443") == 0 and not ASKED)
check("no login in the note", "PASSWORD" not in json.dumps(CACHE))
check("not within a minute: first the film you chose", not due())
older()
speedtest.QUIET["before"] = False
check("quiet only once: not yet", not speedtest.due())
check("a minute later: due", speedtest.due())

# 2. it makes way
VIDEO["on"] = True
check("not during a video", not due())
VIDEO["on"] = False
check("not right after it (the next episode may start)", not speedtest.due() and speedtest.due())
IDLE["s"] = 3
check("not while somebody uses the remote control", not due())
IDLE["s"] = 100
speedtest.searching(True)
check("not during a search", not due())
scrapers._search = lambda meta: ([], None)
scrapers.search({"background": True})
check("a background search does not end yours", not due())
speedtest.searching(False)
check("not just after it: the film may be opening", not due())
HOME.clear()
threading.Timer(0.2, lambda: VIDEO.update(on=True)).start()
started = time.time()
speedtest.run()
check("a video starts: stopped at once, kept for later", time.time() - started < 0.6 and set(CACHE[speedtest.TODO]) == {"debrid", "easynews"} and not STORE)
VIDEO["on"] = False

# 3. measured
ASKED.clear()
speedtest.run()
check("both measured and saved", STORE["debrid_speed.json"]["rate"] > 1e6 and STORE["easynews_speed.json"]["rate"] > 1e6)
check("the note is gone", speedtest.TODO not in CACHE and not due())
check("debrid: own headers, our range", ASKED[0][1].get("X-Extra") == "1" and ASKED[0][1]["Range"].startswith("bytes=0-"))
check("Easynews: signed in", ASKED[1][1].get("Authorization", "").startswith("Basic "))
check("the next search uses it, nothing new to measure", streams.debrid_speed(debrid("/x")) > 1e6 and speedtest.TODO not in CACHE)
check("another Easynews port: unknown until measured", usenet._en_speed(BASE, "file", "8080") == 0 and "easynews" in CACHE[speedtest.TODO])
CACHE.clear()

# 4. a week later: the old speed until the new one is there
STORE["debrid_speed.json"]["at"] -= 8 * 86400
old = STORE["debrid_speed.json"]["rate"]
check("a week later: the old speed, a new one is noted", streams.debrid_speed(debrid("/gone")) == old and "debrid" in CACHE[speedtest.TODO])
speedtest.run()
check("an address that is gone: old speed stays, note away", STORE["debrid_speed.json"]["rate"] == old and speedtest.TODO not in CACHE)
streams.debrid_speed(debrid("/small"))
speedtest.run()
check("too small a file: old speed stays", STORE["debrid_speed.json"]["rate"] == old and any("too little" in line for line in LOGS))
CACHE[speedtest.TODO] = {"debrid": {"url": BASE + "/SECRET a.mkv", "at": 0}}
speedtest.run()
check("a strange address: no crash, note away", speedtest.TODO not in CACHE)
broken = socket.create_server(("127.0.0.1", 0))


def nonsense():
    line = broken.accept()[0]
    line.recv(999)
    line.sendall(b"nonsense SECRET\r\n\r\n")
    line.close()


threading.Thread(target=nonsense, daemon=True).start()
CACHE[speedtest.TODO] = {"debrid": {"url": "http://127.0.0.1:%d/x" % broken.getsockname()[1], "at": 0}}
speedtest.run()
check("a broken answer: no crash, note away", speedtest.TODO not in CACHE)
check("no address or login in the log", not any(word in line for line in LOGS for word in ("SECRET", "PASSWORD", "127.0.0.1", "http")))

print("\nALLES GOED" if not FAILS else "\n%d FOUT" % len(FAILS))
raise SystemExit(1 if FAILS else 0)
