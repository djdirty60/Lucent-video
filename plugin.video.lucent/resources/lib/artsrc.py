# -*- coding: utf-8 -*-
"""Extra pictures for the Kodi library, next to TMDB's: the special fan-made sets of MediUX and the logos, clearart,
discs and banners of fanart.tv. fanart.tv needs your own key, MediUX is switched on (Settings > Lists > Posters);
without them nothing changes.

What comes back is per kind of picture, best first: {'poster': [...], 'fanart': [...], 'clearlogo': [...], ...} and,
for series, {'season': {1: [...]}}. library.py puts these before TMDB's in the .nfo files, so Kodi's 'Choose art'
offers them all and uses the first. Collections (Kodi's movie sets) get theirs the same way, as set.poster etc.

ThePosterDB is not here on purpose: its terms do not allow automated fetching and it has no API."""
import threading
import time
import urllib.parse

import util

FANART = "https://webservice.fanart.tv/v3/"
KEEP = 7 * 86400
FAILED_KEEP = 3600

# fanart.tv field -> Kodi art type
FANART_MOVIE = {"movieposter": "poster", "moviebackground": "fanart", "hdmovielogo": "clearlogo", "movielogo": "clearlogo",
                "hdmovieclearart": "clearart", "movieart": "clearart", "moviedisc": "discart", "moviebanner": "banner",
                "moviethumb": "landscape"}
FANART_TV = {"tvposter": "poster", "showbackground": "fanart", "hdtvlogo": "clearlogo", "clearlogo": "clearlogo",
             "hdclearart": "clearart", "clearart": "clearart", "tvbanner": "banner", "tvthumb": "landscape"}


def fanart_key():
    return util.setting("fanart_key").strip()


def mediux_on():
    import mediux as mx
    return mx.on()


def _lang_rank(lang):
    mine = "nl" if util.NL else "en"
    return {mine: 0, "en": 1, "00": 2, "": 2}.get(lang or "", 3)


def _cached(name, fetch):
    """fetch() once a week per title (a failure: try again after an hour). Never the key in the cache name."""
    hit = util.cache_get("art:" + name, KEEP)
    if hit is not None:
        if hit.get("failed") and time.time() - hit["failed"] < FAILED_KEEP:
            return {}
        if not hit.get("failed"):
            return hit
    try:
        found = fetch()
    except util.HttpError as error:
        if error.status != 404:                                     # 404: this title has no pictures there
            return _failed(name, error)
        found = {}
    except Exception as error:      # noqa: BLE001 - extra pictures are never a reason to stop the library
        return _failed(name, error)
    util.cache_set("art:" + name, found)
    return found


def _failed(name, error):
    util.log("pictures: %s did not answer (%s)" % (name.split(":")[0], getattr(error, "status", type(error).__name__)))
    util.cache_set("art:" + name, {"failed": time.time()})
    return {}


def fanart(kind, ident):
    """kind 'movie' (TMDB id), 'set' (TMDB collection id: fanart.tv keeps collections with the movies) or 'tv' (TVDB id)."""
    key = fanart_key()
    if not key or not ident:
        return {}

    def fetch():
        path = ("tv/%s" if kind == "tv" else "movies/%s") % urllib.parse.quote(str(ident))
        data, _ = util.http(FANART + path + "?" + urllib.parse.urlencode({"api_key": key}), timeout=15)
        data = data or {}
        out = {}
        fields = FANART_TV if kind == "tv" else FANART_MOVIE
        for field, art in fields.items():
            rows = [r for r in data.get(field) or [] if str(r.get("url", "")).startswith("http")]
            rows.sort(key=lambda r: (_lang_rank(r.get("lang")), -int(r.get("likes") or 0)))
            out.setdefault(art, [])
            out[art] += [r["url"] for r in rows if r["url"] not in out[art]]
        if kind == "tv":
            seasons = {}
            rows = sorted(data.get("seasonposter") or [], key=lambda r: (_lang_rank(r.get("lang")), -int(r.get("likes") or 0)))
            for row in rows:
                if str(row.get("season", "")).isdigit() and str(row.get("url", "")).startswith("http"):
                    seasons.setdefault(str(int(row["season"])), []).append(row["url"])
            out["season"] = seasons
        return {k: v for k, v in out.items() if v}
    return _cached("fanart:%s:%s" % (kind, ident), fetch)


def preview(url):
    """A small version for Kodi's choice list (fanart.tv has one for every picture)."""
    if url.startswith("https://assets.fanart.tv/fanart/"):
        return url.replace("/fanart/", "/preview/", 1)
    return url


WAIT = False          # True: ask MediUX right away (one title: Refresh); False: what is known, the rest in the background
QUEUE = "mediux_queue.json"
FILL_PER_ROUND = 40   # titles asked per background round
FILL_GAP = 2.0        # seconds between two titles: MediUX asks to take it easy
_filling = threading.Lock()


def mediux(kind, tmdb_id):
    """kind 'movie', 'set' (TMDB collection id) or 'tv' (TMDB id): MediUX's sets, best first (1.0.30: the new public
    MediUX API, no key; see mediux.py). Once a week per title.
    1.0.33: the library update does not wait for MediUX (up to 9 questions per title made it very slow): it uses what
    Lucent already knows and puts the rest in a queue that the service asks for quietly (fill)."""
    import mediux as mx
    if not tmdb_id or not mx.on():
        return {}
    name = "mediux2:%s:%s" % (kind, tmdb_id)
    if WAIT:
        return _cached(name, lambda: mx.sets(kind, tmdb_id))
    hit = util.cache_get("art:" + name, KEEP)
    if hit is not None and not hit.get("failed"):
        return hit
    queue = util.load_json(QUEUE, [])
    if [kind, str(tmdb_id)] not in queue:
        queue.append([kind, str(tmdb_id)])
        util.save_json(QUEUE, queue)
    return {}


def fill_due():
    import mediux as mx
    return mx.on() and bool(util.load_json(QUEUE, [])) and not mx._paused()


def fill():
    """Service: ask MediUX for the queued titles, a few seconds apart. When the queue is empty and pictures came in,
    the library update is made due, so the .nfo files get them (that update is fast now: everything is known)."""
    if not _filling.acquire(False):          # a round is still busy
        return
    try:
        _fill()
    finally:
        _filling.release()


def _fill():
    import xbmc
    import library
    import mediux as mx
    monitor, asked = xbmc.Monitor(), 0
    for _ in range(FILL_PER_ROUND):
        queue = util.load_json(QUEUE, [])
        if not queue or mx._paused() or xbmc.Player().isPlaying():
            break
        kind, tmdb_id = queue[0]
        _cached("mediux2:%s:%s" % (kind, tmdb_id), lambda: mx.sets(kind, tmdb_id))
        util.save_json(QUEUE, [q for q in util.load_json(QUEUE, []) if q != [kind, tmdb_id]])
        asked += 1
        if monitor.waitForAbort(FILL_GAP):
            return
    left = len(util.load_json(QUEUE, []))
    if asked:
        util.log("pictures: MediUX asked for %d title(s), %d still to go" % (asked, left))
    if asked and not left:
        util.save_json(library.LAST, {"at": 0})        # write the .nfo files with them at the next service round


def order(art, tmdb_urls, from_mediux, from_fanart):
    """One kind of picture, best first: MediUX's special sets lead (so with a MediUX key they are used), then TMDB's
    (the usual first choice), then fanart.tv's; for logos and the kinds TMDB lacks fanart.tv simply adds its own."""
    urls = (from_mediux.get(art) or []) + list(tmdb_urls or []) + (from_fanart.get(art) or [])
    return list(dict.fromkeys(u for u in urls if u))
