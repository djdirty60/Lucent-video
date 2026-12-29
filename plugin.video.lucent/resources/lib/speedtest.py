# -*- coding: utf-8 -*-
"""How fast this box gets files from your debrid service and from Easynews: measured once a week, for the mark 'may be
too heavy' in the list of sources.

1.0.47: never while you wait. Until then the measurement (up to 5 or 6 seconds) was part of the search itself. Now a
search only writes down which file can be used (want); Lucent's service measures later, when nothing plays and nobody
searches, and stops at once when a video or a search starts. The address stays in the cache folder, next to the saved
sources, and goes away after the measurement; it is never written in the log."""
import time
import urllib.request

import xbmc

import util

TODO = "speedtodo"
SEARCHING = "lucent.video.searching"      # Home property: until when a search on screen counts
WAIT = 60                                 # seconds after the search: first the film you chose
KEEP = 12 * 3600                          # an older address may not work any more: the next search gives a new one
IDLE = 20                                 # seconds nobody pressed a key
QUIET = {"before": False}
SIZE = 64 * 1048576
SECONDS = {"debrid": 5, "easynews": 6}


def want(kind, address, **extra):
    """A search found a file to measure with (the address without a login)."""
    todo = util.cache_get(TODO, KEEP)
    todo = todo if isinstance(todo, dict) else {}
    todo[kind] = dict(extra, url=address, at=time.time())
    util.cache_set(TODO, todo)


def searching(on):
    """A search on screen began or ended. After it, half a minute more: a film may be opening."""
    util.HOME.setProperty(SEARCHING, str(time.time() + (120 if on else 30)))


def _busy():
    """Something the measurement has to make way for: a video, a search, or somebody at the remote control (choosing
    a source is a key press, so the measurement is gone before the film opens)."""
    if util.video_playing() or xbmc.getGlobalIdleTime() < IDLE:
        return True
    try:
        return time.time() < float(util.HOME.getProperty(SEARCHING) or 0)
    except ValueError:
        return False


def due():
    """Asked by the service every 30 seconds; it has to be quiet twice in a row (not between two episodes)."""
    todo = util.cache_get(TODO, KEEP)
    if not isinstance(todo, dict) or not todo or _busy():
        QUIET["before"] = False
        return False
    before, QUIET["before"] = QUIET["before"], True
    return before and any(time.time() - row.get("at", 0) >= WAIT for row in todo.values())


def measure(address, head, most, stop=None):
    """(bytes per second or 0, bytes, seconds, seconds until the first byte, why not). The clock starts at the first
    byte; one connection, as Kodi plays it."""
    head = dict(head, Range="bytes=0-%d" % (SIZE - 1))
    asked, started, got = time.time(), None, 0
    with urllib.request.urlopen(urllib.request.Request(address, headers=head), timeout=3) as response:
        while True:
            if stop and stop():
                return 0, got, 0, 0, "stopped"
            block = response.read(65536)
            if not block:
                break
            if started is None:
                started = time.time()
            else:
                got += len(block)
            if time.time() - started >= most:
                break
    seconds = time.time() - (started or asked)
    if got < 4 * 1048576 or seconds <= 0.2:
        return 0, got, seconds, 0, "too little"
    return got / seconds, got, seconds, started - asked, ""


def run():
    """Called by the service, in a thread."""
    import streams
    import usenet
    monitor = xbmc.Monitor()
    todo = util.cache_get(TODO, KEEP)
    for kind, row in list((todo if isinstance(todo, dict) else {}).items()):
        if kind not in SECONDS or not row.get("url"):
            continue
        stopped = False
        try:
            head = streams.speed_head(row) if kind == "debrid" else usenet.speed_head()
            rate, got, seconds, first, why = measure(row["url"], head, SECONDS[kind],
                                                     lambda: monitor.abortRequested() or _busy())
            stopped = why == "stopped"
            if stopped:
                util.log("speed: %s stopped (a video or a search began), again later" % kind)
            elif why:
                util.log("speed: %s: too little to measure (%.1f MB)" % (kind, got / 1048576))
            else:
                util.log("speed: %s %.1f MB/s (%.1f MB in %.1f s, first byte after %.1f s)" % (
                    kind, rate / 1048576, got / 1048576, seconds, first))
                (streams if kind == "debrid" else usenet).save_speed(rate, row)
        except Exception as error:              # also http.client's own errors; their text can hold the address
            util.log("speed: %s not measured (%s)" % (kind, type(error).__name__))
        if stopped:
            return
        left = util.cache_get(TODO, KEEP)
        if isinstance(left, dict) and left.pop(kind, None) is not None:
            if left:
                util.cache_set(TODO, left)
            else:
                util.cache_drop(TODO)
