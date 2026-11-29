# -*- coding: utf-8 -*-
"""Lucent Trailers service: keeps the little stream server (proxy.py) running while Kodi runs."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", "lib"))

import xbmc  # noqa: E402
import xbmcgui  # noqa: E402

import common  # noqa: E402
import proxy  # noqa: E402

home = xbmcgui.Window(10000)
try:
    server, port = proxy.start()
except OSError as error:
    common.log("stream server did not start: %s" % error, xbmc.LOGWARNING)
    server, port = None, 0
if server:
    home.setProperty(proxy.PORT_PROPERTY, str(port))
    common.log("stream server on port %d" % port)
    xbmc.Monitor().waitForAbort()
    home.clearProperty(proxy.PORT_PROPERTY)
    server.shutdown()
