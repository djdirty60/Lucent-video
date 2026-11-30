# -*- coding: utf-8 -*-
"""Lucent Trailers: find the trailer and hand it to Kodi.

Order (Settings > 'Look first at'):
  1. the YouTube trailer TMDb names for this title, in your language first (then English), and the next ones of
     that list when one does not play (removed, private, not in your country ...)
  2. IMDb's own trailer
  3. a YouTube search for 'title year official trailer', where the title has to match
With 'IMDb first' step 2 comes before 1. When YouTube asks this address to prove it is not a robot, YouTube is left
alone for an hour (BLOCK_MINUTES) and IMDb is used right away."""
import re
import time

import xbmc
import xbmcgui
import xbmcplugin

import common
import imdb
import proxy
import tmdb
import youtube

T = common.T
LANGS = ["en", "", "nl", "de", "fr", "es", "it", "pt", "pl", "tr", "sv", "da", "no", "fi"]
BLOCK_MINUTES = 60
MAX_YOUTUBE = 5
STATE = "state.json"
STARTING = "lucent.trailers.starting"   # set when a trailer is handed to Kodi; the service turns it into PLAYING
PLAYING = "lucent.trailers.playing"     # "1" while a Lucent Trailers trailer plays (no subtitle search, see service.py)
KODI = int((xbmc.getInfoLabel("System.BuildVersion") or "21").split(".")[0] or 21)


def languages():
    choice = common.number("language", 0)
    code = LANGS[choice] if 0 <= choice < len(LANGS) else "en"
    if choice == 1:
        code = xbmc.getLanguage(xbmc.ISO_639_1) or "en"
    return list(dict.fromkeys([code, "en"]))


def max_height():
    choice = common.number("max_res", 0)
    if choice in (1, 2, 3):
        return {1: 720, 2: 1080, 3: 2160}[choice]
    match = re.search(r"(\d{3,5})\s*x\s*(\d{3,5})", xbmc.getInfoLabel("System.ScreenResolution") or "")
    height = int(match.group(2)) if match else 1080
    return 2160 if height >= 2160 else 1080 if height >= 1000 else 720


def youtube_blocked():
    return common.load(STATE, {}).get("blocked_until", 0) > time.time()


def block_youtube(reason):
    state = common.load(STATE, {})
    state["blocked_until"] = time.time() + BLOCK_MINUTES * 60
    common.save(STATE, state)
    common.log("YouTube blocks this address (%s): IMDb only for %d minutes" % (reason[:80], BLOCK_MINUTES),
               xbmc.LOGWARNING)


def _port():
    value = xbmcgui.Window(10000).getProperty(proxy.PORT_PROPERTY)
    return int(value) if value.isdigit() else 0


def _item(label, path):
    item = xbmcgui.ListItem(label, path=path, offscreen=True)
    tag = item.getVideoInfoTag()
    tag.setTitle(label)
    tag.setMediaType("video")
    return item


def youtube_item(video_id, label):
    """A ListItem for one YouTube video, or None. Raises youtube.Blocked."""
    try:
        data = youtube.extract(video_id)
    except youtube.Unavailable as error:
        common.log("YouTube %s does not play: %s" % (video_id, str(error)[:100]))
        return None
    port = _port()

    def relay(url):
        return proxy.relay_url(port, url) if port else url
    hdr = KODI >= 22 and common.setting("hdr") == "true" and youtube.has_hdr(data)
    mpd, width, height = youtube.manifest(data, max_height(), relay, hdr)
    if mpd:
        path = proxy.write_mpd("yt_%s.mpd" % video_id, mpd)
        item = _item(label or data["title"], proxy.mpd_url(port, "yt_%s.mpd" % video_id) if port else path)
        item.setProperty("inputstream", "inputstream.adaptive")
        if KODI < 21:
            item.setProperty("inputstream.adaptive.manifest_type", "mpd")
        item.setMimeType("application/dash+xml")
        item.setContentLookup(False)
        if not port:                                    # no proxy: the player sends YouTube's headers itself
            item.setProperty("inputstream.adaptive.stream_headers",
                             "&".join("%s=%s" % (k, common.quote(v)) for k, v in youtube.STREAM_HEADERS.items()))
        if width and height:
            item.setProperty("inputstream.adaptive.stream_res", "%dx%d" % (width, height))
        common.log("YouTube %s: DASH up to %dp%s%s" % (video_id, height, " HDR" if hdr else "", "" if port else " (without proxy)"))
        return item
    single = youtube.muxed(data)
    if single:
        common.log("YouTube %s: only the single 360p stream" % video_id)
        item = _item(label or data["title"], relay(single["url"]))
        item.setContentLookup(False)
        return item
    common.log("YouTube %s: no streams the player can use" % video_id)
    return None


def imdb_item(imdb_id, label):
    try:
        url, name = imdb.trailer(imdb_id, max_height())
    except (common.WebError, ValueError, KeyError, TypeError) as error:
        common.log("IMDb %s: %s" % (imdb_id, error))
        return None
    if not url:
        common.log("IMDb %s: no trailer" % imdb_id)
        return None
    item = _item(label or name, url)
    item.setContentLookup(False)
    if ".m3u8" in url:
        item.setProperty("inputstream", "inputstream.adaptive")
        item.setMimeType("application/vnd.apple.mpegurl")
    common.log("IMDb %s: %s" % (imdb_id, name))
    return item


def _words(text):
    return [w for w in re.sub(r"[^a-z0-9 ]", " ", (text or "").lower()).split() if w not in ("the", "a", "an", "of")]


def search_ids(title, year):
    """YouTube search, kept only when the name holds every word of the title and 'trailer' or 'teaser'."""
    if not title:
        return []
    want = _words(title)
    keep = []
    for video_id, name, seconds in youtube.search("%s %s official trailer" % (title, year or "")):
        words = _words(name)
        if all(w in words for w in want) and ("trailer" in words or "teaser" in words) \
                and (not seconds or 30 <= seconds <= 360):
            keep.append(video_id)
    return keep[:3]


def find(params):
    """The ListItem to play, trying the sources in order. None when nothing plays."""
    video_id = params.get("video_id") or params.get("videoid") or ""
    tmdb_id = params.get("tmdb") or params.get("tmdb_id") or ""
    kind = (params.get("type") or params.get("media_type") or "movie").lower()
    kind = "movie" if kind in ("movie", "movies", "film") else "tv"
    season = params.get("season")
    imdb_id = params.get("imdb") or params.get("imdb_id") or ""
    title, year = params.get("title") or "", params.get("year") or ""
    if not tmdb_id and imdb_id:
        tmdb_id, found_kind = tmdb.from_imdb(imdb_id)
        kind = found_kind or kind
    if tmdb_id:
        info = tmdb.details(tmdb_id, kind)
        title, year = title or info.get("title", ""), year or info.get("year", "")
        imdb_id = imdb_id or info.get("imdb", "")
    label = "%s - Trailer" % title if title else "Trailer"
    langs = languages()

    def youtube_list():
        ids = [video_id] if video_id else []
        if tmdb_id:
            ids += [v[0] for v in tmdb.videos(tmdb_id, kind, langs, season)]
        return list(dict.fromkeys(ids))[:MAX_YOUTUBE]

    steps = ["youtube", "imdb", "search"]
    if common.number("order", 0) == 1:
        steps = ["imdb", "youtube", "search"]
    if common.setting("search") == "false":
        steps.remove("search")
    for step in steps:
        if step in ("youtube", "search") and youtube_blocked():
            common.log("YouTube skipped: it blocked this address less than %d minutes ago" % BLOCK_MINUTES)
            continue
        try:
            if step == "imdb":
                item = imdb_item(imdb_id, label) if imdb_id else None
                if item:
                    return item
                continue
            ids = youtube_list() if step == "youtube" else search_ids(title, year)
            for each in ids:
                item = youtube_item(each, label)
                if item:
                    return item
        except youtube.Blocked as error:
            block_youtube(str(error))
    return None


def play(handle, params):
    started = time.time()
    try:
        item = find(params)
    except Exception as error:                          # never leave Kodi waiting on a busy spinner
        common.log("trailer failed: %s" % error, xbmc.LOGERROR)
        item = None
    if item:
        common.log("trailer found in %.1fs" % (time.time() - started))
        xbmcgui.Window(10000).setProperty(STARTING, str(int(time.time())))
        xbmcplugin.setResolvedUrl(handle, True, item)
        return
    common.log("no trailer found (%.1fs)" % (time.time() - started))
    xbmcgui.Dialog().notification("Lucent Trailers", T("Geen trailer gevonden", "No trailer found"),
                                  xbmcgui.NOTIFICATION_INFO, 3000)
    xbmcplugin.setResolvedUrl(handle, False, xbmcgui.ListItem(offscreen=True))
