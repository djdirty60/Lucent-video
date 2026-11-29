# -*- coding: utf-8 -*-
"""Lucent Trailers: a trailer from IMDb's own video player (no YouTube, no key).

Two ways, the first that answers wins:
1. IMDb's data service (GraphQL, the one imdb.com itself uses): the title's videos with their stream addresses at once.
2. The web pages (below).
Both write a short line to the log when they fail (what IMDb sent back), so a change on IMDb's side shows at once.

IMDb's web pages carry their data as JSON in a <script id="__NEXT_DATA__"> block. The title page names its videos
(id vi..., kind 'Trailer' / 'Clip' ..., length); a video page holds the stream addresses ('playbackURLs': MP4 in a
few sizes and an HLS list). Both are searched by key name rather than by a fixed path, so a small change in IMDb's
page layout does not break it. The stream addresses are signed and expire: never kept."""
import json
import re

import common

HEADERS = {"Accept": "text/html,application/xhtml+xml", "Accept-Language": "en-US,en;q=0.8"}
KINDS = {"trailer": 0, "teaser": 1, "clip": 3, "featurette": 4}
SIZES = {"1080p": 1080, "720p": 720, "480p": 480, "360p": 360, "sd": 480, "hd": 720, "fhd": 1080}


GRAPHQL = "https://caching.graphql.imdb.com/"
GRAPHQL_HEADERS = {"Content-Type": "application/json", "Accept": "application/json", "Origin": "https://www.imdb.com",
                   "Referer": "https://www.imdb.com/", "x-imdb-client-name": "imdb-web-next-localized",
                   "x-imdb-user-language": "en-US", "x-imdb-user-country": "US"}
VIDEO_FIELDS = "id name { value } contentType { displayName { value } } runtime { value } " \
               "playbackURLs { url videoMimeType displayName { value } }"
QUERY = 'query { title(id: "%s") { primaryVideos(first: 8) { edges { node { ' + VIDEO_FIELDS + ' } } } } }'


def _graphql(imdb_id):
    """[{id, kind, name, seconds, streams}] from IMDb's data service, or raises common.WebError."""
    answer = common.fetch(GRAPHQL, data={"query": QUERY % imdb_id}, headers=GRAPHQL_HEADERS, timeout=15)
    if answer.get("errors") and not answer.get("data"):
        raise common.WebError("graphql", json.dumps(answer["errors"])[:200])
    edges = (((answer.get("data") or {}).get("title") or {}).get("primaryVideos") or {}).get("edges") or []
    return [_video(edge.get("node") or {}) for edge in edges if (edge.get("node") or {}).get("id")]


def _video(node):
    kind = _value((node.get("contentType") or {}).get("displayName")).lower()
    return {"id": node["id"], "kind": kind, "name": _value(node.get("name")),
            "seconds": (node.get("runtime") or {}).get("value") or 0, "streams": node.get("playbackURLs") or []}


def _what(text):
    """A few words about a page that was not what we expected (a robot check, an error page ...), for the log."""
    title = re.search(r"<title[^>]*>(.*?)</title>", text or "", re.S | re.I)
    head = re.sub(r"\s+", " ", (title.group(1) if title else (text or "")[:120])).strip()
    return "%d bytes, %s" % (len(text or ""), head[:80])


def _page_data(url):
    html = common.fetch(url, headers=HEADERS, timeout=20, as_json=False)
    match = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', html, re.S)
    if not match:
        raise common.WebError("layout", "no __NEXT_DATA__ (%s)" % _what(html))
    return json.loads(match.group(1))


def _value(node):
    if isinstance(node, dict):
        return node.get("value") or node.get("text") or ""
    return node or ""


def _walk(node, found):
    """Every dict that looks like a video: an id 'vi...' with a kind or stream addresses."""
    if isinstance(node, dict):
        vid = node.get("id")
        if isinstance(vid, str) and re.match(r"^vi\d+$", vid) and ("contentType" in node or "playbackURLs" in node):
            found.append(node)
        for value in node.values():
            _walk(value, found)
    elif isinstance(node, list):
        for value in node:
            _walk(value, found)


def _videos(imdb_id):
    """[{id, kind, name, seconds}] for a title, trailers first."""
    cached = common.recall("imdb|" + imdb_id, 7 * 86400)
    if cached is not None:
        return cached
    nodes = []
    _walk(_page_data("https://www.imdb.com/title/%s/" % imdb_id), nodes)
    videos, seen = [], set()
    for node in nodes:
        if node["id"] in seen:
            continue
        seen.add(node["id"])
        kind = _value((node.get("contentType") or {}).get("displayName")).lower()
        seconds = (node.get("runtime") or {}).get("value") or 0
        videos.append({"id": node["id"], "kind": kind, "name": _value(node.get("name")), "seconds": seconds})
    videos.sort(key=lambda v: (KINDS.get(v["kind"], 2), -(v["seconds"] or 0) if v["seconds"] and v["seconds"] < 300 else 0))
    videos = [v for v in videos if v["kind"] in ("trailer", "teaser") or not v["kind"]][:6]
    common.remember("imdb|" + imdb_id, videos)
    return videos


def _streams(video_id):
    nodes = []
    _walk(_page_data("https://www.imdb.com/video/%s/" % video_id), nodes)
    for node in nodes:
        if node.get("id") == video_id and node.get("playbackURLs"):
            return node["playbackURLs"]
    for node in nodes:
        if node.get("playbackURLs"):
            return node["playbackURLs"]
    return []


def _size(entry):
    label = _value(entry.get("displayName")).lower()
    for key, height in SIZES.items():
        if key in label:
            return height
    match = re.search(r"(\d{3,4})p", label + " " + str(entry.get("videoDefinition") or "").lower())
    return int(match.group(1)) if match else 0


def trailer(imdb_id, max_height=1080):
    """(stream address, name) of the best IMDb trailer, or (None, '')."""
    if not imdb_id or not imdb_id.startswith("tt"):
        return None, ""
    try:
        videos = _graphql(imdb_id)
        videos.sort(key=lambda v: KINDS.get(v["kind"], 2))
        videos = [v for v in videos if v["kind"] in ("trailer", "teaser") or not v["kind"]]
        common.log("IMDb %s via data service: %d trailer(s)" % (imdb_id, len(videos)))
    except (common.WebError, ValueError, AttributeError) as error:
        common.log("IMDb %s data service: %s" % (imdb_id, error))
        videos = None
    if not videos:
        try:
            videos = _videos(imdb_id)
        except (common.WebError, ValueError) as error:
            common.log("IMDb %s web page: %s" % (imdb_id, error))
            return None, ""
    for video in videos:
        streams = video.get("streams") or []
        if not streams:
            try:
                streams = _streams(video["id"])
            except (common.WebError, ValueError) as error:
                common.log("IMDb video %s: %s" % (video["id"], error))
                continue
        mp4 = [s for s in streams if "mp4" in str(s.get("videoMimeType") or s.get("mimeType") or "").lower()
               and s.get("url")]
        under = [s for s in mp4 if 0 < _size(s) <= max_height] or mp4
        if under:
            best = max(under, key=_size)
            return best["url"], video["name"]
        hls = [s for s in streams if s.get("url") and "m3u8" in str(s.get("videoMimeType") or s.get("url")).lower()]
        if hls:
            return hls[0]["url"], video["name"]
    return None, ""
