# -*- coding: utf-8 -*-
"""Lucent Trailers service: keeps the little stream server (proxy.py) running while Kodi runs."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", "lib"))

import xbmc  # noqa: E402
import xbmcgui  # noqa: E402

import json  # noqa: E402
import re  # noqa: E402
import time  # noqa: E402

import clock  # noqa: E402
import common  # noqa: E402
import proxy  # noqa: E402

STARTING = "lucent.trailers.starting"
PLAYING = "lucent.trailers.playing"
ZOOM = "lucent.trailers.zoom"     # how much a trailer is zoomed in ("1.33"), for skins: Kodi's zoom does not reach a
                                  # skin's video window, so a skin can make that window this much bigger itself


ALWAYS_ZOOM = 1.33        # 'always zoom in': takes away bars burnt into a 16:9 picture of a 2.39:1 film


def _ratio(text):
    match = re.search(r"([\d.]+)", text or "")
    try:
        return float(match.group(1)) if match else 0.0
    except ValueError:
        return 0.0


def _screen_ratio():
    match = re.search(r"(\d{3,5})\s*x\s*(\d{3,5})", xbmc.getInfoLabel("System.ScreenResolution") or "")
    return int(match.group(1)) / int(match.group(2)) if match else 16 / 9


def _view_mode(mode):
    answer = xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "Player.SetViewMode",
                                             "params": {"viewmode": mode}}))
    if '"error"' in answer:
        common.log("view mode %s not set: %s" % (mode, answer[:150]))


def fill_screen():
    """No black bars. A picture wider than the screen (a 2.39:1 trailer): Kodi's 'Zoom', a little of the left and right
    side falls off. With 'always zoom in' on: zoom in ALWAYS_ZOOM times, which also takes away bars burnt into a 16:9
    picture (Kodi cannot see those), and cuts the edges of a trailer that had none."""
    always = common.setting("zoom_always") == "true"
    if not always and common.setting("fill_wide") == "false":
        return
    ratio = 0.0
    for _ in range(25):                                 # the picture size is known a moment after the start
        ratio = _ratio(xbmc.getInfoLabel("Player.Process(videodar)") or xbmc.getInfoLabel("VideoPlayer.VideoAspect"))
        if ratio:
            break
        xbmc.sleep(200)
    screen = _screen_ratio()
    if ratio and ratio > screen * 1.04:
        _view_mode("zoom")
        home.setProperty(ZOOM, "%.2f" % (ratio / screen))
        common.log("picture %.2f wider than the screen %.2f: zoom" % (ratio, screen))
    elif always:
        _view_mode({"zoom": ALWAYS_ZOOM})
        home.setProperty(ZOOM, "%.2f" % ALWAYS_ZOOM)
        common.log("always zoom in: %.2fx (picture %.2f)" % (ALWAYS_ZOOM, ratio))


class Watcher(xbmc.Player):
    """Home property PLAYING = "1" while one of our trailers plays, so Lucent Video (and a skin) can see it is a
    trailer: no subtitle search, no subtitle shown."""

    def onAVStarted(self):
        home.clearProperty(ZOOM)
        started = home.getProperty(STARTING)
        home.clearProperty(STARTING)
        try:
            path = self.getPlayingFile()
        except RuntimeError:
            path = ""
        ours = (started.isdigit() and time.time() - int(started) < 60) or "/m/yt_" in path
        if not ours:
            clock.off("something else plays")
        if ours:
            home.setProperty(PLAYING, "1")
            try:
                self.showSubtitles(False)
            except RuntimeError:
                pass
            fill_screen()
        else:
            home.clearProperty(PLAYING)

    def onPlayBackStopped(self):
        home.clearProperty(PLAYING)
        home.clearProperty(ZOOM)
        clock.off("trailer stopped")

    def onPlayBackEnded(self):
        home.clearProperty(PLAYING)
        home.clearProperty(ZOOM)
        clock.off("trailer stopped")

    def onPlayBackError(self):
        home.clearProperty(PLAYING)
        home.clearProperty(ZOOM)
        clock.off("trailer stopped")

home = xbmcgui.Window(10000)
clock.off("Kodi started")                      # turned on for a trailer and not put back (Kodi stopped or crashed)
try:
    server, port = proxy.start()
except OSError as error:
    common.log("stream server did not start: %s" % error, xbmc.LOGWARNING)
    server, port = None, 0
if server:
    home.setProperty(proxy.PORT_PROPERTY, str(port))
    common.log("stream server on port %d" % port)
    watcher = Watcher()
    xbmc.Monitor().waitForAbort()
    clock.off("Kodi stops")
    home.clearProperty(PLAYING)
    home.clearProperty(proxy.PORT_PROPERTY)
    server.shutdown()
