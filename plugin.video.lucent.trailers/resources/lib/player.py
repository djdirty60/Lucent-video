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
import threading
import time

import xbmc
import xbmcgui
import xbmcplugin

import clock
import common
import imdb
import proxy
import tmdb
import youtube

T = common.T
LANGS = ["en", "", "nl", "de", "fr", "es", "it", "pt", "pl", "tr", "sv", "da", "no", "fi"]
BLOCK_MINUTES = 60
MAX_YOUTUBE = 5
SMOOTH_FPS = (30, 60)                   # these fit 60 Hz evenly: smooth in the skin's small window (Kodi keeps 60 Hz there)
SMOOTH_LOOK = 3                         # how many other trailers of the same kind and language are looked at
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


def fps_of(data):
    """Frames per second of the picture Lucent Trailers would play (the highest height under the limit), 0 unknown."""
    videos = [f for f in data.get("formats") or [] if f.get("kind") == "video" and f.get("height")]
    under = [f for f in videos if f["height"] <= max_height()] or videos
    if not under:
        return 0
    top = max(f["height"] for f in under)
    return max(f.get("fps") or 0 for f in under if f["height"] == top)


def height_of(data):
    videos = [f["height"] for f in data.get("formats") or [] if f.get("kind") == "video" and f.get("height")]
    under = [h for h in videos if h <= max_height()] or videos
    return max(under) if under else 0


def smooth_first(entries, extracted):
    """'Smooth in the small window': most trailers are 24 frames a second, which does not fit the 60 Hz that Kodi
    keeps in a skin's small window (it judders there). When the first trailer is not 30 or 60 frames a second,
    the next few of the same kind (Trailer, Teaser ...) and language are looked at, at the same time; the first of
    those that is 30 or 60 frames a second, in at least the same picture height, goes first. Otherwise nothing
    changes. entries: [(id, kind, language)]; extracted: {id: data} is filled for the ones looked at."""
    if not entries:
        return []
    ids = [e[0] for e in entries]
    first, kind, lang = entries[0]
    try:
        extracted[first] = youtube.extract(first)
    except youtube.Unavailable:
        return ids
    fps = fps_of(extracted[first])
    if not fps or fps in SMOOTH_FPS:
        return ids
    others = [e[0] for e in entries[1:] if e[1] == kind and e[2] == lang][:SMOOTH_LOOK]
    if not others:
        common.log("smooth: %s is %d frames a second, no other %s to choose" % (first, fps, kind or "trailer"))
        return ids
    found = {}

    def look(video_id):
        try:
            found[video_id] = youtube.extract(video_id)
        except Exception:  # noqa: BLE001 - one that does not play is simply not chosen
            pass
    threads = [threading.Thread(target=look, args=(v,), daemon=True) for v in others]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(4)
    extracted.update(found)
    need = min(height_of(extracted[first]), 1080)
    for video_id in others:
        data = found.get(video_id)
        if data and fps_of(data) in SMOOTH_FPS and height_of(data) >= need:
            common.log("smooth: %s is %d frames a second: %s (%d) goes first" % (first, fps, video_id, fps_of(data)))
            return [video_id] + [i for i in ids if i != video_id]
    common.log("smooth: %s is %d frames a second; none of %d others is 30 or 60" % (first, fps, len(others)))
    return ids


def youtube_item(video_id, label, data=None):
    """A ListItem for one YouTube video, or None. Raises youtube.Blocked."""
    try:
        data = data or youtube.extract(video_id)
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

    extracted = {}

    def youtube_list():
        listed = tmdb.videos(tmdb_id, kind, langs, season) if tmdb_id else []
        entries = [(v[0], v[3], v[2]) for v in listed]
        if video_id:
            known = [e for e in entries if e[0] == video_id]
            entries = known[:1] + [e for e in entries if e[0] != video_id]
            if not known:
                same = entries[0][1:] if entries else ("Trailer", "")
                entries.insert(0, (video_id,) + tuple(same))
        seen, unique = set(), []
        for entry in entries:
            if entry[0] not in seen:
                seen.add(entry[0])
                unique.append(entry)
        if common.setting("smooth") != "false":
            return smooth_first(unique, extracted)[:MAX_YOUTUBE]
        return [e[0] for e in unique][:MAX_YOUTUBE]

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
                item = youtube_item(each, label, extracted.get(each))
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
        if common.setting("smooth") != "false" and clock.windowed():
            clock.on()                                  # Kodi reads it when the video opens: before setResolvedUrl
        xbmcgui.Window(10000).setProperty(STARTING, str(int(time.time())))
        xbmcplugin.setResolvedUrl(handle, True, item)
        return
    common.log("no trailer found (%.1fs)" % (time.time() - started))
    xbmcgui.Dialog().notification("Lucent Trailers", T("Geen trailer gevonden", "No trailer found"),
                                  xbmcgui.NOTIFICATION_INFO, 3000)
    xbmcplugin.setResolvedUrl(handle, False, xbmcgui.ListItem(offscreen=True))
