# -*- coding: utf-8 -*-
"""Dolby Vision Profile 7 FEL films: the public lists of github.com/delosdinh/kodi-fel-list (the same lists TMDbHelper
reads). Each list is a JSON array of {"id": tmdb id, "title", "imdb_id", "mediatype": "movie", "release_year", "rank"}.
Kept 12 hours; when GitHub cannot be reached the last copy is shown."""
import util

T = util.T
BASE = "https://raw.githubusercontent.com/delosdinh/kodi-fel-list/main/fel-%s.json"
LISTS = (("mine", T("Op je lijsten in FEL", "On your lists in FEL")),
         ("all", T("Alle FEL-films", "All FEL movies")),
         ("latest", T("Nieuwste 50", "Latest 50")),
         ("catalogue", T("Catalogus (vanaf 51)", "Catalogue (51 and on)")),
         ("upcoming", T("Binnenkort op FEL", "Upcoming FEL releases")))
KEEP = 12 * 3600


def pairs(key):
    """[(kind, tmdb id)] of one list, in its own order (rank)."""
    if key == "mine":
        return mine()
    if key not in dict(LISTS):
        return []
    cache = "fel_%s" % key
    rows = util.cache_get(cache, KEEP)
    if rows is None:
        data, _head = util.http(BASE % key)
        if isinstance(data, list):
            rows = data
            util.cache_set(cache, rows)
        else:
            rows = util.cache_get(cache, 365 * 86400) or []
            util.log("FEL list %s: GitHub gave no list, %d from the last copy" % (key, len(rows)))
    rows = sorted((r for r in rows if isinstance(r, dict) and r.get("id")), key=lambda r: r.get("rank") or 0)
    return [("tvshow" if r.get("mediatype") in ("show", "tv", "tvshow") else "movie", str(r["id"])) for r in rows]


# --- FEL news: a film of your watchlist or collection that comes out on FEL Blu-ray -------------------------------
import time  # noqa: E402

NEWS = "fel_news.json"          # {"at": last check, "known": [tmdb ids already told], "baseline": True}
EVERY = 12 * 3600


def due():
    return util.flag("fel_news") and time.time() - util.load_json(NEWS, {}).get("at", 0) > EVERY


def _yours():
    """TMDB ids of the films on your watchlist and in your collection."""
    import tracker
    ids = set()
    for name in ("watchlist_movie", "collection_movie"):
        try:
            ids.update(str(i) for k, i in tracker.pairs(name) if k == "movie")
        except Exception:  # noqa: BLE001 - one list that cannot be read: the other still counts
            pass
    return ids


def mine():
    """[(kind, id)] of the FEL films that are on your lists, newest FEL release first (the order of the list)."""
    yours = _yours()
    return [p for p in pairs("all") if p[1] in yours]


def run():
    """Twice a day, never during a video: new FEL films on your lists get a message (the first round only notes them)."""
    data = util.load_json(NEWS, {})
    data["at"] = time.time()
    util.save_json(NEWS, data)
    found = [i for _k, i in mine()]
    known = set(data.get("known") or [])
    new = [i for i in found if i not in known]
    data["known"] = sorted(known | set(found))
    first = not data.get("baseline")
    data["baseline"] = True
    util.save_json(NEWS, data)
    util.log("FEL news: %d of your films are on FEL, %d new%s" % (len(found), len(new), " (first round: noted only)" if first else ""))
    if first or not new:
        return
    import tmdb
    names = [m.get("title") for m in tmdb.many([("movie", i) for i in new[:3]]) if m.get("title")]
    text = ", ".join(names) + (T(" en %d meer", " and %d more") % (len(new) - len(names)) if len(new) > len(names) else "")
    util.notify(T("Nu op FEL-Blu-ray: %s", "Now on FEL Blu-ray: %s") % text, "Dolby Vision FEL")
