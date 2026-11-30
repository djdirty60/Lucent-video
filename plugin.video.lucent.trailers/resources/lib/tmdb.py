# -*- coding: utf-8 -*-
"""Lucent Trailers: the trailers TMDb knows for a film, series or season, best first, and the IMDb number."""
import common

API = "https://api.themoviedb.org/3/"
# The same free, non-commercial key as Lucent Video (it only reads public film and series data). A key of your own
# in Lucent Trailers' settings goes first.
KEY = "81d47c322f4bbec199751d9f55e8dda1"
TYPES = {"Trailer": 0, "Teaser": 1, "Clip": 3, "Featurette": 4}


def _key():
    return common.setting("tmdb_key").strip() or KEY


def get(path, **params):
    params["api_key"] = _key()
    query = "&".join("%s=%s" % (k, common.quote(v)) for k, v in sorted(params.items()))
    cache = "tmdb|%s|%s" % (path, "&".join("%s=%s" % kv for kv in sorted(params.items()) if kv[0] != "api_key"))
    hit = common.recall(cache, 86400)
    if hit is not None:
        return hit
    data = common.fetch(API + path + "?" + query, headers={"Accept": "application/json"})
    common.remember(cache, data)
    return data


def kind_path(kind):
    return "movie" if kind == "movie" else "tv"


def videos(tmdb_id, kind, languages, season=None):
    """[(youtube id, name, language, type)] in order: your languages in order, then any other; official trailers first."""
    want = ",".join(dict.fromkeys(list(languages) + ["null"]))
    found = []
    paths = []
    if season is not None and kind != "movie":
        paths.append("tv/%s/season/%s/videos" % (tmdb_id, season))
    paths.append("%s/%s/videos" % (kind_path(kind), tmdb_id))
    for path in paths:
        try:
            results = get(path, include_video_language=want).get("results") or []
        except common.WebError as error:
            common.log("TMDb %s: %s" % (path, error))
            continue
        found += [r for r in results if r.get("site") == "YouTube" and r.get("key")]
        if found:
            break                                       # a season with its own trailer: use that one

    def order(video):
        lang = video.get("iso_639_1") or ""
        rank = languages.index(lang) if lang in languages else len(languages)
        return (rank, TYPES.get(video.get("type"), 2), not video.get("official"), -int(video.get("size") or 0),
                "" if not video.get("published_at") else video["published_at"][::-1])
    found.sort(key=order)
    seen, out = set(), []
    for video in found:
        if video["key"] not in seen:
            seen.add(video["key"])
            out.append((video["key"], video.get("name") or "", video.get("iso_639_1") or "", video.get("type") or ""))
    return out


def details(tmdb_id, kind):
    """{'title', 'year', 'imdb'} of a film or series."""
    try:
        data = get("%s/%s" % (kind_path(kind), tmdb_id), append_to_response="external_ids", language="en-US")
    except common.WebError:
        return {}
    date = data.get("release_date") or data.get("first_air_date") or ""
    imdb = data.get("imdb_id") or (data.get("external_ids") or {}).get("imdb_id") or ""
    return {"title": data.get("title") or data.get("name") or "", "year": date[:4], "imdb": imdb}


def from_imdb(imdb_id):
    """(tmdb id, kind) for an IMDb number, or (None, None)."""
    try:
        data = get("find/%s" % imdb_id, external_source="imdb_id")
    except common.WebError:
        return None, None
    for key, kind in (("movie_results", "movie"), ("tv_results", "tv")):
        if data.get(key):
            return str(data[key][0]["id"]), kind
    return None, None
