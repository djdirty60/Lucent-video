# -*- coding: utf-8 -*-
"""Dolby Vision Profile 7 FEL films: the public lists of github.com/delosdinh/kodi-fel-list (the same lists TMDbHelper
reads). Each list is a JSON array of {"id": tmdb id, "title", "imdb_id", "mediatype": "movie", "release_year", "rank"}.
Kept 12 hours; when GitHub cannot be reached the last copy is shown."""
import util

T = util.T
BASE = "https://raw.githubusercontent.com/delosdinh/kodi-fel-list/main/fel-%s.json"
LISTS = (("all", T("Alle FEL-films", "All FEL movies")),
         ("latest", T("Nieuwste 50", "Latest 50")),
         ("catalogue", T("Catalogus (vanaf 51)", "Catalogue (51 and on)")),
         ("upcoming", T("Binnenkort op FEL", "Upcoming FEL releases")))
KEEP = 12 * 3600


def pairs(key):
    """[(kind, tmdb id)] of one list, in its own order (rank)."""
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
