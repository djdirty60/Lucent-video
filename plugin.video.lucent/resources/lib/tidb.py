# -*- coding: utf-8 -*-
"""Where the intro, the recap ('previously on'), the credits and the preview of a film or episode begin and end, built
into Lucent Video.

1. TheIntroDB (theintrodb.org). No key is needed; with your own key (setting tidb_key) you get more requests a day.
    GET https://api.theintrodb.org/v4/media?tmdb_id=<id>[&season=<s>&episode=<e>][&duration_ms=<ms>]
    -> {"intro": [{"start_ms", "end_ms"}], "recap": [...], "credits": [...], "preview": [...]}
   end_ms can be missing: then the part runs to the end of the video. Asked by TMDB number (Lucent's own numbering).
   Only when TheIntroDB cannot place that number (404 with code media_not_found or episode_not_found) it is asked once
   more by TVDB number (series) or IMDb number (films).
2. IntroDB (introdb.app), another database, only when TheIntroDB has nothing. No key.
    GET https://api.introdb.app/segments?imdb_id=tt..&season=<s>&episode=<e>  (films: &is_movie=true)
    -> {"intro": {"start_ms", "end_ms"} or null, "recap", "outro", "post_credits"}"""
import json
import re
import urllib.error
import urllib.parse
import urllib.request

import util

API = "https://api.theintrodb.org/v4/media"
SECOND = "https://api.introdb.app/segments"
SECOND_NAME = "IntroDB"
SECOND_KINDS = {"intro": "intro", "recap": "recap", "outro": "credits", "post_credits": "post_credits"}
KINDS = ("intro", "recap", "credits", "preview")
KEEP = 7 * 86400
KEEP_NONE = 86400          # in neither: ask again tomorrow
UNPLACED = ("media_not_found", "episode_not_found")


def _url(meta, total=0, by=None):
    query = {by[0]: by[1]} if by else {"tmdb_id": meta["tmdb"]}
    if meta.get("kind") == "episode":
        query.update(season=int(meta["season"]), episode=int(meta["episode"]))
    if total:
        query["duration_ms"] = int(total * 1000)
    return API + "?" + urllib.parse.urlencode(query)


def _get(url, key=""):
    """(answer, HTTP status, code of the error). Status 0: no answer. Never a problem for playback."""
    head = {"User-Agent": "Lucent-Video", "Accept": "application/json"}
    if key:
        head["Authorization"] = "Bearer %s" % key
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=head), timeout=8) as response:
            answer = json.loads(response.read().decode("utf-8"))
            return (answer if isinstance(answer, dict) else {}), 200, ""
    except urllib.error.HTTPError as error:
        try:
            code = str(json.loads(error.read().decode("utf-8")).get("code") or "")
        except Exception:           # noqa: BLE001 - an error without a readable reason
            code = ""
        return {}, error.code, code
    except Exception as error:      # noqa: BLE001 - no answer: nothing to skip
        return {}, 0, type(error).__name__


def _has_parts(data):
    return any((data or {}).get(kind) for kind in KINDS)


def _first(meta, total):
    """TheIntroDB: (answer, sure). sure: it really does not know it (not: no connection)."""
    key = util.setting("tidb_key")
    data, status, code = _get(_url(meta, total), key)
    if status == 404 and code in UNPLACED:
        by = ("tvdb_id", str(meta.get("tvdb") or "")) if meta.get("kind") == "episode" else ("imdb_id", str(meta.get("imdb") or ""))
        if by[1]:
            data, status, second = _get(_url(meta, total, by), key)
            util.log("TheIntroDB: %s by TMDB number, by %s: %s" % (code, by[0].split("_")[0].upper(), "found" if _has_parts(data) else second or status))
            code = second
    if status != 200 and not (status == 404 and code in UNPLACED):
        util.log("TheIntroDB: %s" % (("HTTP %s %s" % (status, code)).strip() if status else code))
    return data, status in (200, 404)


def _second(meta):
    """IntroDB, in the shape of TheIntroDB: (answer, sure)."""
    imdb = str(meta.get("imdb") or "")
    if not re.match(r"tt\d{7,8}$", imdb):
        return {}, True
    query = {"imdb_id": imdb}
    if meta["kind"] == "movie":
        query["is_movie"] = "true"
    else:
        if int(meta["season"]) < 1:                 # it does not know specials
            return {}, True
        query.update(season=int(meta["season"]), episode=int(meta["episode"]))
    data, status, code = _get(SECOND + "?" + urllib.parse.urlencode(query))
    out = {}
    for theirs, ours in SECOND_KINDS.items():
        row = data.get(theirs)
        if isinstance(row, dict) and row.get("start_ms") is not None:
            out[ours] = [{"start_ms": row["start_ms"], "end_ms": row.get("end_ms")}]
    if out:
        out["source"] = SECOND_NAME
    util.log("IntroDB: %s" % (", ".join(k for k in out if k != "source") or ("nothing" if status in (200, 404) else
                              ("HTTP %s" % status if status else code))))
    return out, status in (200, 404)


def segments(meta, total=0):
    """{kind: [(start seconds, end seconds or None)]} for a film or episode; {} when nobody knows it. From IntroDB also
    "source": "IntroDB", and "post_credits" when a film has a scene after the credits."""
    if not meta or meta.get("kind") not in ("movie", "episode") or not meta.get("tmdb"):
        return {}
    key = "tidb5%s:%s:%s" % (meta["tmdb"], meta.get("season") or "", meta.get("episode") or "")
    data = util.cache_get(key, KEEP)
    if data and data.get("none") and util.cache_get(key, KEEP_NONE) is None:
        data = None                                     # was in neither: look again after a day
    if data is None:
        data, sure = _first(meta, total)
        if not _has_parts(data):
            data, sure_too = _second(meta)
            sure = sure and sure_too
        if sure:
            util.cache_set(key, data or {"none": True})
    out = {}
    for kind in KINDS + ("post_credits",):
        rows = []
        for row in (data or {}).get(kind) or []:
            start, end = row.get("start_ms"), row.get("end_ms")
            if start is None:
                continue
            start = start / 1000.0
            end = end / 1000.0 if end is not None else None
            if end is not None and end - start < 2:
                continue
            if total and start >= total:                # of a longer version of this film or episode
                continue
            rows.append((start, end))
        if rows:
            out[kind] = sorted(rows, key=lambda part: part[0])
    if out and (data or {}).get("source"):
        out["source"] = data["source"]
    return out
