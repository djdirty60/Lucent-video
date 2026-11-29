# -*- coding: utf-8 -*-
"""Lucent Trailers. Addresses other add-ons and skins can use:

    plugin://plugin.video.lucent.trailers/play/?tmdb=27205&type=movie
    plugin://plugin.video.lucent.trailers/play/?tmdb=1399&type=tv[&season=2]
    plugin://plugin.video.lucent.trailers/play/?imdb=tt1375666
    plugin://plugin.video.lucent.trailers/play/?video_id=YQHsXMglC9A[&tmdb=...&type=...]

Extra (all optional): title=, year=. With tmdb or imdb, a YouTube trailer that does not play is replaced by the next
one, by IMDb's trailer or by a YouTube search."""
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", "lib"))

import xbmcgui  # noqa: E402
import xbmcplugin  # noqa: E402

import common  # noqa: E402

T = common.T


def main():
    handle = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].lstrip("-").isdigit() else -1
    params = dict(urllib.parse.parse_qsl((sys.argv[2] if len(sys.argv) > 2 else "").lstrip("?")))
    path = urllib.parse.urlparse(sys.argv[0]).path.strip("/")
    if path == "play" or params.get("action") == "play" or params.get("video_id") or params.get("tmdb") \
            or params.get("imdb"):
        import player
        player.play(handle, params)
        return
    if params.get("action") == "settings":
        common.ADDON.openSettings()
        return
    rows = [(T("Test: trailer van Inception", "Test: trailer of Inception"),
             "plugin://%s/play/?tmdb=27205&type=movie" % common.ID, True),
            (T("Test: trailer van Breaking Bad", "Test: trailer of Breaking Bad"),
             "plugin://%s/play/?tmdb=1396&type=tv" % common.ID, True),
            (T("Instellingen", "Settings"), "plugin://%s/?action=settings" % common.ID, False)]
    for label, url, playable in rows:
        item = xbmcgui.ListItem(label, offscreen=True)
        if playable:
            item.setProperty("IsPlayable", "true")
        xbmcplugin.addDirectoryItem(handle, url, item, False)
    xbmcplugin.endOfDirectory(handle)


main()
