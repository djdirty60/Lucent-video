# -*- coding: utf-8 -*-
"""Lucent Trailers service: keeps the little stream server (proxy.py) running while Kodi runs."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", "lib"))

import xbmc  # noqa: E402
import xbmcgui  # noqa: E402

import time  # noqa: E402

import common  # noqa: E402
import proxy  # noqa: E402

STARTING = "lucent.trailers.starting"
PLAYING = "lucent.trailers.playing"


class Watcher(xbmc.Player):
    """Home property PLAYING = "1" while one of our trailers plays, so Lucent Video (and a skin) can see it is a
    trailer: no subtitle search, no subtitle shown."""

    def onAVStarted(self):
        started = home.getProperty(STARTING)
        home.clearProperty(STARTING)
        try:
            path = self.getPlayingFile()
        except RuntimeError:
            path = ""
        ours = (started.isdigit() and time.time() - int(started) < 60) or "/m/yt_" in path
        if ours:
            home.setProperty(PLAYING, "1")
            try:
                self.showSubtitles(False)
            except RuntimeError:
                pass
        else:
            home.clearProperty(PLAYING)

    def onPlayBackStopped(self):
        home.clearProperty(PLAYING)

    def onPlayBackEnded(self):
        home.clearProperty(PLAYING)

    def onPlayBackError(self):
        home.clearProperty(PLAYING)

home = xbmcgui.Window(10000)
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
    home.clearProperty(PLAYING)
    home.clearProperty(proxy.PORT_PROPERTY)
    server.shutdown()
